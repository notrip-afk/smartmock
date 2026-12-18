import random
import string
import types
import typing
import uuid
from copy import deepcopy
from dataclasses import Field as DataclassField
from dataclasses import fields, is_dataclass
from decimal import Decimal
from enum import Enum
from fractions import Fraction
from math import ceil, floor, inf, isfinite, lcm, nextafter
from sys import float_info
from typing import (
    Annotated,
    Any,
    Literal,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
)
from uuid import UUID

from smartmock._patterns import generate_pattern
from smartmock._pydantic import (
    _NormalizedConstraints,
    get_field_annotation,
    get_input_field_name,
    get_model_fields,
    is_pydantic_model,
    validate_model,
)
from smartmock._pydantic import get_field_config as get_pydantic_field_config
from smartmock.fields import get_field_config
from smartmock.strategies import StrategyResolver

_METADATA_KEY = "smartmock"
_MAX_NESTING_DEPTH = 10
_MAX_DECIMAL_SCALE = 1000


def _combine_constraint_maps(
    first: dict[str, Any],
    second: dict[str, Any],
) -> dict[str, Any]:
    combined = dict(first)
    for name in ("ge", "gt"):
        values = [value for value in (first.get(name), second.get(name)) if value is not None]
        if values:
            combined[name] = max(values)
    for name in ("le", "lt"):
        values = [value for value in (first.get(name), second.get(name)) if value is not None]
        if values:
            combined[name] = min(values)

    values = [
        value for value in (first.get("min_length"), second.get("min_length")) if value is not None
    ]
    if values:
        combined["min_length"] = max(values)
    for name in ("max_length", "max_digits", "decimal_places"):
        values = [value for value in (first.get(name), second.get(name)) if value is not None]
        if values:
            combined[name] = min(values)

    multiples = []
    for source in (first, second):
        value = source.get("multiple_of")
        if value is not None:
            multiples.extend(value if isinstance(value, tuple) else (value,))
    if multiples:
        combined["multiple_of"] = tuple(dict.fromkeys(multiples))

    patterns = {
        value for value in (first.get("pattern"), second.get("pattern")) if value is not None
    }
    if len(patterns) > 1:
        raise ValueError("multiple distinct patterns; pattern intersections are not supported")
    if patterns:
        combined["pattern"] = patterns.pop()
    return combined


def _integer_interval(config: dict) -> tuple[int, int]:
    lower_values = [
        _integer_bound(config[name], lower=True)
        for name in ("min", "ge")
        if config.get(name) is not None
    ]
    if config.get("gt") is not None:
        lower_values.append(floor(config["gt"]) + 1)

    upper_values = [
        _integer_bound(config[name], lower=False)
        for name in ("max", "le")
        if config.get(name) is not None
    ]
    if config.get("lt") is not None:
        upper_values.append(ceil(config["lt"]) - 1)

    has_lower = bool(lower_values)
    has_upper = bool(upper_values)
    if config.get("multiple_of") is not None and not has_lower and not has_upper:
        return 0, 100

    minimum = max(lower_values) if has_lower else 18
    maximum = min(upper_values) if has_upper else 100
    if minimum > maximum:
        if has_lower and not has_upper:
            maximum = minimum + 82
        elif has_upper and not has_lower:
            minimum = maximum - 82

    return minimum, maximum


def _float_interval(config: dict) -> tuple[float, float]:
    lower_values = [
        _float_bound(config[name], lower=True)
        for name in ("min", "ge")
        if config.get(name) is not None
    ]
    if config.get("gt") is not None:
        strict_lower = _float_bound(config["gt"], lower=True)
        lower_values.append(nextafter(strict_lower, inf))

    upper_values = [
        _float_bound(config[name], lower=False)
        for name in ("max", "le")
        if config.get(name) is not None
    ]
    if config.get("lt") is not None:
        strict_upper = _float_bound(config["lt"], lower=False)
        upper_values.append(nextafter(strict_upper, -inf))

    has_lower = bool(lower_values)
    has_upper = bool(upper_values)
    if config.get("multiple_of") is not None and not has_lower and not has_upper:
        return 0.0, 1000.0

    minimum = max(lower_values) if has_lower else 1.0
    maximum = min(upper_values) if has_upper else 1000.0
    if minimum > maximum:
        if has_lower and not has_upper:
            maximum = min(minimum + 999.0, float_info.max)
        elif has_upper and not has_lower:
            minimum = max(-float_info.max, maximum - 999.0)

    return minimum, maximum


def _is_float_multiple(value: float, multiple: Any) -> bool:
    try:
        divisor = float(multiple)
    except (OverflowError, TypeError, ValueError):
        return False
    if not isfinite(value) or not isfinite(divisor) or divisor == 0:
        return False
    quotient = value / divisor
    if not isfinite(quotient):
        return False
    try:
        product = round(quotient) * divisor
    except OverflowError:
        return False
    return isfinite(product) and abs(value - product) <= 1e-9


def _as_fraction(
    value: Any,
    *,
    field_name: str,
    constraint: str,
) -> Fraction:
    if isinstance(value, bool):
        raise ValueError(f"Field '{field_name}': {constraint} must be a finite number")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"Field '{field_name}': {constraint} must be finite")
        return Fraction(value)
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float) and isfinite(value):
        return Fraction(Decimal(str(value)))
    raise ValueError(f"Field '{field_name}': {constraint} must be a finite number")


def _common_multiple(
    values: tuple[Any, ...],
    *,
    field_name: str,
) -> Fraction:
    fractions = [
        _as_fraction(
            value,
            field_name=field_name,
            constraint="multiple_of",
        )
        for value in values
    ]
    denominator = 1
    for value in fractions:
        denominator = lcm(denominator, value.denominator)
    scaled_values = [
        abs(value.numerator * (denominator // value.denominator)) for value in fractions
    ]
    numerator = 1
    for value in scaled_values:
        numerator = lcm(numerator, value)
    return Fraction(numerator, denominator)


def _generate_float(
    config: dict,
    rng: random.Random,
    field_name: str,
) -> float:
    minimum, maximum = _float_interval(config)
    non_negative_multiple = bool(config.get("_non_negative_float_multiple_of"))
    if non_negative_multiple:
        if maximum < 0:
            raise ValueError(
                f"Field '{field_name}': Pydantic 2.0 rejects negative "
                "float multiple_of values and the requested range has "
                "no non-negative float"
            )
        minimum = max(minimum, 0.0)
    if minimum > maximum:
        raise ValueError(f"Field '{field_name}': constraints contain no representable float values")

    multiples = config.get("multiple_of")
    if multiples:
        step = _common_multiple(multiples, field_name=field_name)
        divisors = []
        for multiple in multiples:
            try:
                divisor = float(multiple)
            except (OverflowError, TypeError, ValueError):
                divisor = None
            if divisor is not None and isfinite(divisor) and divisor > 0:
                divisors.append(divisor)
        has_lower = any(config.get(name) is not None for name in ("min", "ge", "gt"))
        has_upper = any(config.get(name) is not None for name in ("max", "le", "lt"))
        if divisors:
            smallest_divisor = min(divisors)
            if smallest_divisor <= 1.0:
                limit = float_info.max * smallest_divisor
                minimum = max(minimum, -limit)
                maximum = min(maximum, limit)
        if minimum > maximum and not has_lower and maximum >= 0:
            minimum = -maximum
        if minimum > maximum:
            raise ValueError(
                f"Field '{field_name}': no float satisfies multiple_of within the requested range"
            )
        # Compute candidate index range using exact Fraction/Decimal arithmetic.
        # The per-candidate validation below uses _is_float_multiple which applies
        # Pydantic's tolerance-based multiple_of semantics (tolerance=1e-9, rounded
        # quotient check), so we expand the index range when it is empty to avoid
        # rejecting valid representable floats whose exact indices are distorted
        # by decimal string conversion precision artifacts.
        lower_index = ceil(Fraction(Decimal(str(minimum))) / step)
        upper_index = floor(Fraction(Decimal(str(maximum))) / step)

        if lower_index > upper_index:
            span_width = floor(Fraction(82) / step)
            if not has_lower and has_upper:
                upper_index = floor(Fraction(Decimal(str(maximum))) / step)
                lower_index = upper_index - span_width
                if non_negative_multiple:
                    lower_index = max(0, lower_index)
                    minimum = 0.0
                else:
                    minimum = -float_info.max
            elif has_lower and not has_upper:
                lower_index = ceil(Fraction(Decimal(str(minimum))) / step)
                upper_index = lower_index + span_width
                maximum = float_info.max
            elif not has_lower and not has_upper:
                lower_index = 0
                upper_index = max(1, floor(Fraction(Decimal(str(maximum))) / step))
            else:
                # Both bounds present – expand symmetrically.
                lower_index = max(0, ceil(Fraction(Decimal(str(minimum))) / step) - span_width)
                upper_index = floor(Fraction(Decimal(str(maximum))) / step) + span_width

        # Generate candidates from the (possibly expanded) index range and
        # validate each with _is_float_multiple, which applies Pydantic's
        # tolerance-based multiple_of checking. This is the authoritative check;
        # the index-range arithmetic is only a heuristic to limit the search.
        try:
            step_float = float(step)
        except (OverflowError, ValueError):
            step_float = None
        if step_float is not None and not isfinite(step_float):
            step_float = None
        span = max(1, upper_index - lower_index + 1)
        for offset in range(min(span, 256)):
            index = lower_index + (offset % span)
            candidates = []
            try:
                candidates.append(float(step * index))
            except (OverflowError, ValueError):
                pass
            if step_float is not None:
                try:
                    candidates.append(float(step_float * index))
                except (OverflowError, ValueError):
                    pass
            for value in candidates:
                if (
                    isfinite(value)
                    and minimum <= value <= maximum
                    and all(_is_float_multiple(value, multiple) for multiple in multiples)
                ):
                    return value
        raise ValueError(
            f"Field '{field_name}': no representable float satisfies "
            "multiple_of within the requested range"
        )

    fraction = rng.random()
    value = minimum * (1.0 - fraction) + maximum * fraction
    if value < minimum:
        return minimum
    if value > maximum:
        return maximum
    return value


def _as_decimal(value: Any, *, field_name: str, constraint: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"Field '{field_name}': {constraint} must be a finite number")
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, float) and isfinite(value):
        result = Decimal(str(value))
    else:
        raise ValueError(f"Field '{field_name}': {constraint} must be a finite number")
    if not result.is_finite():
        raise ValueError(f"Field '{field_name}': {constraint} must be finite")
    return result


def _decimal_components(value: Decimal) -> tuple[int, int, int]:
    """Return (total_digits, whole_digits, fractional_digits).

    Pydantic ignores trailing fractional zeroes but counts leading
    fractional zeroes as decimal places and among total digits.
    """
    if not value.is_finite():
        raise ValueError("Decimal precision constraints require a finite value")
    _, digits, exponent = value.as_tuple()
    if not isinstance(exponent, int):
        raise ValueError("Decimal exponent must be an integer")
    significant_digits = list(digits)
    while len(significant_digits) > 1 and significant_digits[-1] == 0:
        significant_digits.pop()
        exponent += 1
    # Check if all remaining digits are zero (handles the [0] case where
    # any([0]) is False in Python because 0 is falsy).
    if all(d == 0 for d in significant_digits):
        # Value is effectively zero; compute digit counts from exponent
        fractional_digits = max(0, -exponent)
        whole_digits = max(0, len(significant_digits) + exponent)
        return whole_digits + fractional_digits, whole_digits, fractional_digits
    fractional_digits = max(0, -exponent)
    whole_digits = max(0, len(significant_digits) + exponent)
    return whole_digits + fractional_digits, whole_digits, fractional_digits


def _decimal_satisfies_precision(
    value: Decimal,
    *,
    max_digits: int | None,
    decimal_places: int | None,
) -> bool:
    total_digits, whole_digits, fractional_digits = _decimal_components(value)
    if decimal_places is not None and fractional_digits > decimal_places:
        return False
    if max_digits is not None:
        if total_digits > max_digits:
            return False
        if decimal_places is not None:
            max_whole_digits = max(0, max_digits - decimal_places)
            if whole_digits > max_whole_digits:
                return False
    return True


def _decimal_from_coefficient(coefficient: int, scale: int) -> Decimal:
    digits = tuple(int(character) for character in str(abs(coefficient)))
    return Decimal(
        (
            int(coefficient < 0),
            digits,
            -scale,
        )
    )


def _decimal_integer_digits(value: Decimal) -> int:
    if value == 0:
        return 0
    return max(0, value.adjusted() + 1)


def _decimal_scale(value: Decimal) -> int:
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int):
        raise ValueError("Decimal exponent must be an integer")
    return max(0, -exponent)


def _generate_decimal(
    config: dict,
    rng: random.Random,
    field_name: str,
) -> Decimal:
    lower_values = [
        _as_decimal(
            config[name],
            field_name=field_name,
            constraint=name,
        )
        for name in ("min", "ge")
        if config.get(name) is not None
    ]
    strict_lowers = (
        [_as_decimal(config["gt"], field_name=field_name, constraint="gt")]
        if config.get("gt") is not None
        else []
    )
    upper_values = [
        _as_decimal(
            config[name],
            field_name=field_name,
            constraint=name,
        )
        for name in ("max", "le")
        if config.get(name) is not None
    ]
    strict_uppers = (
        [_as_decimal(config["lt"], field_name=field_name, constraint="lt")]
        if config.get("lt") is not None
        else []
    )
    lower_values.extend(strict_lowers)
    upper_values.extend(strict_uppers)
    has_lower = bool(lower_values)
    has_upper = bool(upper_values)

    lower = max(lower_values) if has_lower else Decimal("-999999")
    upper = min(upper_values) if has_upper else Decimal("999999")
    if has_lower and not has_upper:
        upper = lower + Decimal("1999998")
    elif has_upper and not has_lower:
        lower = upper - Decimal("1999998")

    max_digits = config.get("max_digits")
    decimal_places = config.get("decimal_places")
    if max_digits == 0:
        raise ValueError(f"Field '{field_name}': max_digits=0 cannot satisfy any Decimal")
    multiples = config.get("multiple_of", ())
    decimal_multiples = tuple(
        _as_decimal(
            multiple,
            field_name=field_name,
            constraint="multiple_of",
        )
        for multiple in multiples
    )
    precision_values = [lower, upper, *decimal_multiples]
    required_scale = max(
        (_decimal_scale(value) for value in precision_values),
        default=0,
    )
    max_scale = max(4, required_scale)
    if decimal_places is not None:
        max_scale = min(max_scale, decimal_places)
    if max_digits is not None:
        max_scale = min(max_scale, max_digits)
    if max_scale > _MAX_DECIMAL_SCALE:
        raise ValueError(f"Field '{field_name}': decimal precision exceeds safe limit")
    if (max_digits is not None or decimal_places is not None) and any(
        _decimal_integer_digits(value) > 15 for value in precision_values
    ):
        raise ValueError(f"Field '{field_name}': decimal precision exceeds safe limit")

    lower_fraction = Fraction(lower)
    upper_fraction = Fraction(upper)
    strict_lower_fraction = Fraction(max(strict_lowers)) if strict_lowers else None
    strict_upper_fraction = Fraction(min(strict_uppers)) if strict_uppers else None

    for scale in range(max_scale, -1, -1):
        ticks = 10**scale
        lower_tick = ceil(lower_fraction * ticks)
        if strict_lower_fraction is not None:
            lower_tick = max(
                lower_tick,
                floor(strict_lower_fraction * ticks) + 1,
            )
        upper_tick = floor(upper_fraction * ticks)
        if strict_upper_fraction is not None:
            upper_tick = min(
                upper_tick,
                ceil(strict_upper_fraction * ticks) - 1,
            )

        if max_digits is not None:
            clamp_digits = min(
                max_digits,
                15 + max_scale,
            )
            coefficient_limit = 10**clamp_digits - 1
            lower_tick = max(lower_tick, -coefficient_limit)
            upper_tick = min(upper_tick, coefficient_limit)
            if decimal_places is not None:
                whole_digits_limit = min(
                    15,
                    max(0, max_digits - decimal_places),
                )
                magnitude_limit = 10**whole_digits_limit * ticks - 1
                lower_tick = max(lower_tick, -magnitude_limit)
                upper_tick = min(upper_tick, magnitude_limit)

        period = 1
        for multiple in decimal_multiples:
            scaled = Fraction(multiple) * ticks
            period = lcm(period, abs(scaled.numerator))
        first_index = ceil(Fraction(lower_tick, period))
        last_index = floor(Fraction(upper_tick, period))
        if first_index > last_index:
            continue
        if config.get("_decimal_nonzero") and first_index <= 0 <= last_index:
            nonzero_ranges = []
            if first_index < 0:
                nonzero_ranges.append((first_index, -1))
            if last_index > 0:
                nonzero_ranges.append((1, last_index))
            if not nonzero_ranges:
                continue
            first_index, last_index = rng.choice(nonzero_ranges)

        index = rng.randint(first_index, last_index)
        coefficient = period * index
        value = _decimal_from_coefficient(coefficient, scale)
        if not _decimal_satisfies_precision(
            value,
            max_digits=max_digits,
            decimal_places=decimal_places,
        ):
            continue
        value_fraction = Fraction(value)
        if any(
            Fraction(multiple) == 0 or (value_fraction / Fraction(multiple)).denominator != 1
            for multiple in decimal_multiples
        ):
            continue
        return value

    raise ValueError(
        f"Field '{field_name}': no Decimal satisfies the numeric and precision constraints"
    )


def _generate_constrained_number(
    field_type: type,
    config: dict,
    rng: random.Random,
    *,
    field_name: str,
) -> int | float | Decimal:
    if field_type is Decimal:
        return _generate_decimal(config, rng, field_name)

    if field_type is int:
        if (
            config.get("min") is not None
            and config.get("max") is not None
            and config["min"] > config["max"]
        ):
            raise ValueError("min cannot be greater than max")

        minimum, maximum = _integer_interval(config)
        if minimum > maximum:
            if config.get("min") is not None and config.get("max") is not None:
                raise ValueError("min cannot be greater than max")
            raise ValueError(f"Field '{field_name}': numeric constraints contain no valid integer")

        multiples = config.get("multiple_of")
        if multiples:
            step = _common_multiple(multiples, field_name=field_name)
            integer_step = step.numerator
            first_index = ceil(Fraction(minimum, integer_step))
            last_index = floor(Fraction(maximum, integer_step))
            if first_index > last_index:
                has_lower = any(config.get(name) is not None for name in ("min", "ge", "gt"))
                has_upper = any(config.get(name) is not None for name in ("max", "le", "lt"))
                span = max(1, 82 // integer_step)
                if not has_lower and has_upper:
                    last_index = floor(Fraction(maximum, integer_step))
                    first_index = last_index - (span - 1)
                elif has_lower and not has_upper:
                    first_index = ceil(Fraction(minimum, integer_step))
                    last_index = first_index + (span - 1)
                elif not has_lower and not has_upper:
                    first_index = last_index = 0
                else:
                    raise ValueError(
                        f"Field '{field_name}': no integer satisfies "
                        "multiple_of within the requested range"
                    )
            return rng.randint(first_index, last_index) * integer_step

        return rng.randint(minimum, maximum)

    return _generate_float(config, rng, field_name)


def _merge_generation_constraints(
    field_config: dict,
    normalized_constraints: dict,
    *,
    compatibility: dict | None = None,
) -> dict:
    config = dict(field_config)
    if config.get("min") is None:
        for name in ("ge", "gt"):
            if name in normalized_constraints:
                config[name] = normalized_constraints[name]
    if config.get("max") is None:
        for name in ("le", "lt"):
            if name in normalized_constraints:
                config[name] = normalized_constraints[name]

    for name in ("multiple_of", "pattern", "max_digits", "decimal_places"):
        if name in normalized_constraints:
            config[name] = normalized_constraints[name]
    for name in ("min_length", "max_length"):
        if config.get(name) is None and name in normalized_constraints:
            config[name] = normalized_constraints[name]

    compatibility = compatibility or {}
    if compatibility.get("tuple_max_length_exclusive"):
        if "max_length" in normalized_constraints and field_config.get("max_length") is None:
            config["_tuple_max_length_exclusive"] = True
    if compatibility.get("ascii_pattern_only"):
        if "pattern" in normalized_constraints:
            config["_ascii_pattern_only"] = True
    if compatibility.get("non_negative_float_multiple_of"):
        if "multiple_of" in normalized_constraints:
            config["_non_negative_float_multiple_of"] = True
    if compatibility.get("decimal_nonzero"):
        if (
            normalized_constraints.get("max_digits") is not None
            and normalized_constraints.get("decimal_places") is not None
            and normalized_constraints["max_digits"] == normalized_constraints["decimal_places"]
        ):
            config["_decimal_nonzero"] = True
    return config


def _validate_field_config(
    field_name: str,
    field_type: type,
    config: dict,
) -> None:
    """Validate field configuration for compatibility and consistency.

    Checks:
    - numeric constraint compatibility with types (ge/gt/le/lt/multiple_of);
    - length constraint validity (min_length/max_length must be non-negative integers);
    - Annotated metadata consistency;
    - Union constraint compatibility;
    - raises TypeError for incompatible constraints (not ValueError).

    Preserves Pydantic 2.0 Field semantics where applicable.
    """
    # Get the effective type, Unwrapping Annotated if needed
    effective_type = field_type
    origin = get_origin(field_type)
    if origin is Annotated:
        effective_type = get_args(field_type)[0]

    origin = get_origin(effective_type)
    if origin in (Union, types.UnionType):
        variants = [variant for variant in get_args(effective_type) if variant is not type(None)]
    else:
        variants = [effective_type]
    variants = [
        get_args(variant)[0] if get_origin(variant) is Annotated else variant
        for variant in variants
    ]

    # Numeric constraint compatibility
    for name in ("ge", "gt", "le", "lt"):
        value = config.get(name)
        if value is not None:
            if isinstance(value, bool):
                raise TypeError(f"Field '{field_name}': {name} cannot be a boolean")
            if not isfinite(value):
                if name in ("ge", "lt") and value < 0:
                    raise TypeError(f"Field '{field_name}': {name} cannot be negative infinity")
                if name in ("le", "gt") and value > 0:
                    raise TypeError(f"Field '{field_name}': {name} cannot be positive infinity")
                if name in ("ge", "le") and value == 0:
                    pass  # zero is fine
                else:
                    raise TypeError(f"Field '{field_name}': {name} must be finite")

    # Field(min=..., max=...) and normalized Pydantic bounds both represent
    # numeric constraints. Validate them before defaults/factories are returned.
    numeric_constraint_names = ("min", "max", "ge", "gt", "le", "lt", "multiple_of")

    has_numeric_constraints = any(config.get(name) is not None for name in numeric_constraint_names)
    if has_numeric_constraints and any(
        variant not in (int, float, Decimal) for variant in variants
    ):
        if origin in (Union, types.UnionType):
            raise TypeError(
                f"Field '{field_name}': Union contains incompatible type with min/max constraints"
            )
        raise TypeError(
            f"Field '{field_name}': numeric min/max constraints are not "
            f"valid for {getattr(effective_type, '__name__', effective_type)} type"
        )

    multiples = config.get("multiple_of")
    if multiples is not None:
        if not isinstance(multiples, tuple):
            multiples = (multiples,)
        for value in multiples:
            if isinstance(value, bool):
                raise TypeError(f"Field '{field_name}': multiple_of cannot be a boolean")
            if not isfinite(value):
                raise TypeError(f"Field '{field_name}': multiple_of must be finite")

    # Length constraint validity
    for name in ("min_length", "max_length"):
        value = config.get(name)
        if value is not None:
            if not isinstance(value, int):
                raise TypeError(
                    f"Field '{field_name}': {name} must be an integer, got {type(value).__name__}"
                )
            if isinstance(value, bool):
                raise TypeError(
                    f"Field '{field_name}': {name} must be a non-negative integer, "
                    f"got boolean value"
                )
            if value < 0:
                raise TypeError(f"Field '{field_name}': {name} must be non-negative, got {value!r}")

    has_length_constraints = any(
        config.get(name) is not None for name in ("min_length", "max_length")
    )
    length_types = (str, bytes, bytearray)
    length_origins = (tuple, list, set, frozenset, dict)
    if has_length_constraints and any(
        variant not in length_types and get_origin(variant) not in length_origins
        for variant in variants
    ):
        if origin in (Union, types.UnionType):
            raise TypeError(
                f"Field '{field_name}': Union contains incompatible type with length constraints"
            )
        raise TypeError(
            f"Field '{field_name}': min_length/max_length constraints are "
            f"not valid for {getattr(effective_type, '__name__', effective_type)} type"
        )

    if config.get("pattern") is not None and any(variant is not str for variant in variants):
        raise TypeError(f"Field '{field_name}': pattern constraint is only valid for str type")

    has_decimal_constraints = any(
        config.get(name) is not None for name in ("max_digits", "decimal_places")
    )
    if has_decimal_constraints and any(variant is not Decimal for variant in variants):
        raise TypeError(
            f"Field '{field_name}': decimal precision constraints are only valid for Decimal fields"
        )


def _integer_bound(value: Any, *, lower: bool) -> int:
    if isinstance(value, bool):
        raise ValueError("Integer fields require numeric min/max values")

    if isinstance(value, float) and not isfinite(value):
        raise ValueError("Numeric bounds must be finite")

    try:
        integer_value = ceil(value) if lower else floor(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("Integer fields require numeric min/max values") from exc

    return integer_value


def _float_bound(value: Any, *, lower: bool) -> float:
    if isinstance(value, float) and not isfinite(value):
        raise ValueError("Float bounds must be finite and representable")

    try:
        converted = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        if lower and value < 0:
            return -float_info.max
        if not lower and value > 0:
            return float_info.max

        raise ValueError("Float bounds must be finite and representable") from exc

    if not isfinite(converted):
        if lower and value < 0:
            return -float_info.max
        if not lower and value > 0:
            return float_info.max

        raise ValueError("Float bounds must be finite and representable")

    if lower and converted < value:
        converted = nextafter(converted, inf)
    elif not lower and converted > value:
        converted = nextafter(converted, -inf)

    if not isfinite(converted):
        raise ValueError("Float bounds must be finite and representable")

    return converted


def _tuple_constraint_config(field_name: str, config: dict) -> dict:
    tuple_config = dict(config)
    if not tuple_config.get("_tuple_max_length_exclusive"):
        return tuple_config

    maximum = tuple_config["max_length"] - 1
    minimum = tuple_config.get("min_length", 0)
    if minimum > maximum:
        raise ValueError(
            f"Field '{field_name}': Pydantic 2.0 tuple max_length "
            "validation rejects values equal to the declared maximum"
        )
    tuple_config["max_length"] = maximum
    return tuple_config


def generate_value(
    field_name: str,
    field_type: Any,
    rng: random.Random,
    config: dict | None = None,
    *,
    use_faker: bool = False,
    _typed_dict_depth: int = 0,
) -> Any:
    """Generate a value based on its Python type and field configuration."""

    field_type, annotated_config = _unwrap_annotated(field_type)
    annotated_config = dict(annotated_config)
    annotated_constraints = annotated_config.pop(
        "_generation_constraints",
        {},
    )
    annotated_compatibility = annotated_config.pop(
        "_generation_compatibility",
        {},
    )
    field_config = dict(config or {})
    normalized_constraints = field_config.pop(
        "_generation_constraints",
        {},
    )
    compatibility = field_config.pop(
        "_generation_compatibility",
        {},
    )
    if annotated_constraints:
        normalized_constraints = _combine_constraint_maps(
            normalized_constraints,
            annotated_constraints,
        )
    if annotated_compatibility:
        compatibility = {**annotated_compatibility, **compatibility}

    for constraint in ("min", "max", "min_length", "max_length"):
        if field_config.get(constraint) is None:
            field_config.pop(constraint, None)

    field_config = {**annotated_config, **field_config}
    explicit_constraints = any(
        field_config.get(name) is not None for name in ("min", "max", "min_length", "max_length")
    )
    config = _merge_generation_constraints(
        field_config,
        normalized_constraints,
        compatibility=compatibility,
    )

    _validate_field_config(field_name, field_type, config)

    if "default" in config:
        return deepcopy(config["default"])

    if "factory" in config:
        return config["factory"]()

    if "choices" in config:
        return deepcopy(rng.choice(config["choices"]))

    origin = get_origin(field_type)
    args = get_args(field_type)

    if field_type is type(None):
        return None

    if origin is Literal:
        if not args:
            raise TypeError("Literal must contain at least one value")

        return rng.choice(args)

    if origin in (Union, types.UnionType):
        non_none_types = [arg for arg in args if arg is not type(None)]

        if len(non_none_types) < len(args):
            if rng.random() < 0.2:
                return None

        if not non_none_types:
            raise TypeError(f"Union must contain at least one non-None type: {field_type}")

        selected_type = rng.choice(non_none_types)
        if selected_type is type(None):
            return None

        recursive_config = dict(field_config)
        if normalized_constraints:
            recursive_config["_generation_constraints"] = normalized_constraints
        if compatibility:
            recursive_config["_generation_compatibility"] = compatibility
        return generate_value(
            field_name,
            selected_type,
            rng,
            recursive_config,
            use_faker=use_faker,
            _typed_dict_depth=_typed_dict_depth,
        )

    if normalized_constraints and not explicit_constraints:
        if isinstance(field_type, type):
            custom_strategy = StrategyResolver._resolve_custom_strategy(
                field_name,
                field_type,
            )
            if custom_strategy is not None:
                return custom_strategy.generate(rng)

    numeric_type = field_type in (int, float, Decimal)
    has_numeric_constraints = any(
        config.get(name) is not None
        for name in (
            "min",
            "max",
            "ge",
            "gt",
            "le",
            "lt",
            "multiple_of",
        )
    )
    has_decimal_constraints = any(
        config.get(name) is not None for name in ("max_digits", "decimal_places")
    )
    if numeric_type and (
        has_numeric_constraints or (field_type is Decimal and has_decimal_constraints)
    ):
        return _generate_constrained_number(
            field_type,
            config,
            rng,
            field_name=field_name,
        )

    has_string_constraints = any(
        config.get(name) is not None for name in ("min_length", "max_length", "pattern")
    )
    if field_type is str and has_string_constraints:
        if config.get("pattern") is not None:
            try:
                return generate_pattern(
                    config["pattern"],
                    rng,
                    min_length=config.get("min_length"),
                    max_length=config.get("max_length"),
                    ascii_only=config.get(
                        "_ascii_pattern_only",
                        False,
                    ),
                )
            except ValueError as exc:
                raise ValueError(f"Field '{field_name}': {exc}") from exc

        length = _get_length(config, rng)
        return "".join(rng.choices(string.ascii_letters, k=length))

    if field_type in (bytes, bytearray) and any(
        config.get(name) is not None for name in ("min_length", "max_length")
    ):
        value = rng.randbytes(_get_length(config, rng))
        return bytearray(value) if field_type is bytearray else value

    if origin is list:
        if len(args) != 1:
            raise TypeError("List must specify its element type")

        return [
            generate_value(
                field_name,
                args[0],
                rng,
                use_faker=use_faker,
                _typed_dict_depth=_typed_dict_depth,
            )
            for _ in range(_get_length(config, rng))
        ]

    if origin is dict:
        if len(args) != 2:
            raise TypeError("Dict must specify key and value types")

        key_type, value_type = args

        # Build candidates first: their actual count is authoritative when
        # the finite-cardinality estimator is conservative or incomplete.
        key_candidates = _build_candidate_set(key_type, rng, field_name)
        cardinality = (
            len(key_candidates) if key_candidates is not None else _finite_cardinality(key_type)
        )
        explicit_min = config.get("min_length")
        if cardinality is not None and explicit_min is not None and explicit_min > cardinality:
            raise ValueError(
                f"Requested min_length {explicit_min} for dict field '{field_name}' "
                f"exceeds the finite cardinality of {cardinality}"
            )
        target_length = _get_length(
            config,
            rng,
            max_cardinality=cardinality,
            field_name=field_name,
        )

        # If we have finite candidates, use them directly
        if key_candidates is not None:
            if target_length > len(key_candidates):
                raise ValueError(
                    f"Could not generate {target_length} unique keys for "
                    f"dict field '{field_name}': "
                    f"type has finite cardinality of {len(key_candidates)}"
                )

            # Shuffle candidates using RNG, then pick first target_length
            candidate_list = list(key_candidates)
            rng.shuffle(candidate_list)
            key_set = set(candidate_list[:target_length])

            # Now generate values for each key
            result = {}
            for key in key_set:
                value = generate_value(
                    field_name,
                    value_type,
                    rng,
                    use_faker=use_faker,
                    _typed_dict_depth=_typed_dict_depth,
                )
                result[key] = value

            return result

        # Fall back to original attempt-based generation
        result = {}

        max_attempts = _max_unique_attempts(target_length)
        attempts = 0

        while len(result) < target_length and attempts < max_attempts:
            attempts += 1
            key = generate_value(
                "key",
                key_type,
                rng,
                use_faker=use_faker,
                _typed_dict_depth=_typed_dict_depth,
            )

            try:
                hash(key)
            except TypeError as exc:
                raise TypeError(
                    f"Generated key for dict field '{field_name}' must be hashable"
                ) from exc

            if key in result:
                continue

            value = generate_value(
                field_name,
                value_type,
                rng,
                use_faker=use_faker,
                _typed_dict_depth=_typed_dict_depth,
            )
            result[key] = value

        if len(result) < target_length:
            raise ValueError(
                f"Could not generate {target_length} unique keys "
                f"for dict field '{field_name}' after {max_attempts} attempts. "
                "Check the key type or reduce min_length."
            )

        return result

    if origin is tuple:
        if not args:
            raise TypeError("Tuple must specify element types")

        tuple_config = _tuple_constraint_config(field_name, config)
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(
                generate_value(
                    field_name,
                    args[0],
                    rng,
                    use_faker=use_faker,
                    _typed_dict_depth=_typed_dict_depth,
                )
                for _ in range(_get_length(tuple_config, rng))
            )

        if tuple_config.get("min_length") is not None or tuple_config.get("max_length") is not None:
            length = len(args)
            minimum = tuple_config.get("min_length", 0)
            maximum = tuple_config.get("max_length", length)

            if not minimum <= length <= maximum:
                raise ValueError(
                    "Tuple length is fixed by its annotation "
                    "and does not satisfy Field length constraints"
                )

        return tuple(
            generate_value(
                field_name,
                item_type,
                rng,
                use_faker=use_faker,
                _typed_dict_depth=_typed_dict_depth,
            )
            for item_type in args
        )

    if origin in (set, frozenset):
        if len(args) != 1:
            raise TypeError("Set must specify its element type")

        # Build candidates first so their actual count takes precedence over
        # an incomplete/conservative cardinality estimate.
        set_type = args[0]
        candidates = _build_candidate_set(set_type, rng, field_name)
        cardinality = len(candidates) if candidates is not None else _finite_cardinality(set_type)
        explicit_min = config.get("min_length")
        if cardinality is not None and explicit_min is not None and explicit_min > cardinality:
            raise ValueError(
                f"Requested min_length {explicit_min} for set field '{field_name}' "
                f"exceeds the finite cardinality of {cardinality}"
            )
        target_length = _get_length(
            config,
            rng,
            max_cardinality=cardinality,
            field_name=field_name,
        )

        # If candidates are unknown, use attempt-based generation.
        if candidates is None:
            max_attempts = _max_unique_attempts(target_length)
            attempts = 0

            result = set()

            while len(result) < target_length and attempts < max_attempts:
                attempts += 1
                value = generate_value(
                    field_name,
                    args[0],
                    rng,
                    use_faker=use_faker,
                    _typed_dict_depth=_typed_dict_depth,
                )

                try:
                    result.add(value)
                except TypeError as exc:
                    raise TypeError(
                        f"Generated element for set field '{field_name}' must be hashable"
                    ) from exc

            if len(result) < target_length:
                raise ValueError(
                    f"Could not generate {target_length} unique elements "
                    f"for set field '{field_name}' after {max_attempts} attempts. "
                    "Check the element type or reduce min_length."
                )

            return frozenset(result) if origin is frozenset else result

        # We have a finite candidate list - generate exactly target_length unique values
        if target_length > len(candidates):
            raise ValueError(
                f"Could not generate {target_length} unique elements for set field '{field_name}': "
                f"type has finite cardinality of {len(candidates)}"
            )

        result = set()
        # Shuffle candidates using RNG, then pick first target_length
        candidate_list = list(candidates)
        rng.shuffle(candidate_list)
        for i in range(target_length):
            result.add(candidate_list[i])

        return frozenset(result) if origin is frozenset else result

    is_enum_type = isinstance(field_type, type) and issubclass(field_type, Enum)
    if field_type is UUID or is_enum_type:
        custom_strategy = StrategyResolver._resolve_custom_strategy(
            field_name,
            field_type,
        )
        if custom_strategy is not None:
            return custom_strategy.generate(rng)

    if field_type is UUID:
        return uuid.UUID(
            int=rng.getrandbits(128),
            version=4,
        )

    if _is_typed_dict(field_type):
        return mock(
            field_type,
            use_faker=use_faker,
            _rng=rng,
            _typed_dict_depth=_typed_dict_depth,
        )

    if is_pydantic_model(field_type):
        custom_strategy = StrategyResolver._resolve_custom_strategy(
            field_name,
            field_type,
        )
        if custom_strategy is not None:
            return custom_strategy.generate(rng)

        return mock(
            field_type,
            use_faker=use_faker,
            _rng=rng,
            _typed_dict_depth=_typed_dict_depth,
        )

    if is_enum_type:
        enum_type = cast(type[Enum], field_type)
        return rng.choice(list(enum_type))

    if isinstance(field_type, type) and is_dataclass(field_type):
        return mock(
            field_type,
            use_faker=use_faker,
            _rng=rng,
            _typed_dict_depth=_typed_dict_depth,
        )

    if use_faker:
        strategy = StrategyResolver.resolve(
            field_name,
            field_type,
            use_faker=True,
        )
    else:
        strategy = StrategyResolver.resolve(field_name, field_type)

    return strategy.generate(rng)


def _generate_instance(
    cls: type,
    rng: random.Random,
    *,
    use_faker: bool,
    _typed_dict_depth: int,
) -> Any:
    typed_dict_class = _is_typed_dict(cls)
    pydantic_class = is_pydantic_model(cls)
    if _typed_dict_depth >= _MAX_NESTING_DEPTH:
        if typed_dict_class:
            class_kind = "TypedDict"
        elif pydantic_class:
            class_kind = "Pydantic model"
        else:
            class_kind = "dataclass"
        raise ValueError(
            f"Maximum {class_kind} nesting depth ({_MAX_NESTING_DEPTH}) exceeded for {cls.__name__}"
        )

    current_depth = _typed_dict_depth + 1
    if typed_dict_class:
        type_hints = get_type_hints(cls, include_extras=True)
        required_keys, optional_keys, field_types = _get_typed_dict_fields(cls, type_hints)
        values = {}

        for field_name in sorted(field_types):
            if (
                field_name in optional_keys
                and field_name not in required_keys
                and rng.random() >= 0.5
            ):
                continue

            values[field_name] = generate_value(
                field_name,
                field_types[field_name],
                rng,
                use_faker=use_faker,
                _typed_dict_depth=current_depth,
            )

        return values

    if pydantic_class:
        values = {}
        for field_name, field_info in get_model_fields(cls).items():
            field_type = get_field_annotation(
                cls,
                field_name,
                field_info,
            )
            config = get_pydantic_field_config(
                cls,
                field_name,
                field_info,
            )
            input_name = get_input_field_name(
                cls,
                field_name,
                field_info,
            )
            values[input_name] = generate_value(
                field_name,
                field_type,
                rng,
                config,
                use_faker=use_faker,
                _typed_dict_depth=current_depth,
            )

        return validate_model(cls, values)

    type_hints = get_type_hints(cls, include_extras=True)
    values = {}

    for dataclass_field in fields(cls):
        if not dataclass_field.init:
            continue

        config = get_field_config(dataclass_field)
        field_type = type_hints.get(
            dataclass_field.name,
            dataclass_field.type,
        )

        values[dataclass_field.name] = generate_value(
            dataclass_field.name,
            field_type,
            rng,
            config,
            use_faker=use_faker,
            _typed_dict_depth=current_depth,
        )

    return cls(**values)


def _finite_cardinality(tp: type) -> int | None:
    """Return the number of distinct values for a type, or None if unknown.

    Used to set max_cardinality for dict and set fields.

    Guarantees:
    - Does NOT call user-defined __hash__ or __eq__ unless values are
      known to be plain hashable (via built-in hash()).
    - Returns None for unknown or unsafe cardinality.
    - bool | None is always 3.
    - Nested Union cardinality is not summed without safe dedup.
    - Literal with unhashable or custom objects returns None.
    - Enum: returns the number of enum members, using built-in iteration.
    """

    if get_origin(tp) is Annotated:
        candidates = _build_candidate_set(
            tp,
            random.Random(0),
            "value",
        )
        return None if candidates is None else len(candidates)

    # Handle Enum types - use built-in iteration to get member count
    if isinstance(tp, type) and issubclass(tp, Enum):
        # Use built-in iteration to count members without calling __hash__/__eq__
        try:
            enum_type = cast(type[Enum], tp)
            return len({id(member) for member in enum_type.__members__.values()})
        except (TypeError, ValueError):
            return None

    # Handle bool | None -> 3 (PEP 604 and typing.Union)
    # Detect by inspecting the union's args: if the type has exactly two
    # args and one is bool and the other is NoneType, cardinality is 3.
    args = get_args(tp)
    if len(args) == 2:
        a, b = args
        if (a is bool and b is type(None)) or (a is type(None) and b is bool):
            return 3

    # --- Literal types ---
    origin = get_origin(tp)
    if origin is Literal:
        args = get_args(tp)
        # Filter out Ellipsis sentinel
        values = [v for v in args if v is not ...]
        if not values:
            return None

        # Determine which types are "safe" for cardinality counting:
        # only exact built-in types (int, str, bool, float, complex, bytes,
        # tuple, frozenset, range, type objects, None).  Any custom class
        # instance makes the whole Literal unsafe – we cannot invoke its
        # __hash__ / __eq__ without risking surprising behaviour.
        _safe_literal_types = (
            int,
            float,
            complex,
            bool,
            str,
            bytes,
            tuple,
            frozenset,
            range,
            type,
            type(None),
        )
        # Verify every value is an exact instance of a safe type.
        # Use type(v) is T (identity of the class) rather than isinstance
        # to reject subclasses and custom types.
        all_safe = True
        for v in values:
            if type(v) not in _safe_literal_types:
                all_safe = False
                break
        if not all_safe:
            # Contains custom or unsafe type – do not call its __hash__ /
            # __eq__; return None per the constraints.
            return None

        # All values are of known-safe built-in types.  Count unique values
        # using pairwise identity+equality (no set()/dict.fromkeys()).
        unique: list = []
        for v in values:
            is_dup = False
            for u in unique:
                if u is v or u == v:
                    is_dup = True
                    break
            if not is_dup:
                unique.append(v)
        return len(unique)

    # --- Union types (typing.Union and PEP 604 A | B) ---
    origin = get_origin(tp)
    up = getattr(tp, "__origin__", None)
    if origin is Union or up is Union:
        # Check if any arg is a Literal with unsafe (custom) values.
        # If so, the entire Union is unsafe -> return None.
        for arg in get_args(tp):
            arg_origin = get_origin(arg)
            if arg_origin is Literal:
                for val in get_args(arg):
                    if type(val) not in (
                        int,
                        float,
                        complex,
                        bool,
                        str,
                        bytes,
                        tuple,
                        frozenset,
                        range,
                        type,
                        type(None),
                    ):
                        # Custom or unsafe type in Literal -> entire Union is None.
                        return None
        # All Literal values in the Union are safe built-in types.
        # Count unique values across all Literal args using identity+equality
        # (no set(), no dict.fromkeys()).
        seen: list = []
        total = 0
        for arg in get_args(tp):
            arg_origin = get_origin(arg)
            if arg_origin is Literal:
                for val in get_args(arg):
                    already = False
                    for s in seen:
                        if s is val or s == val:
                            already = True
                            break
                    if not already:
                        seen.append(val)
                        total += 1
            # Also handle nested Union – do NOT simply add its result;
            # return None to avoid unsafely summing cardinalities without
            # proven intersection removal.
            elif get_origin(arg) is Union:
                # Conservative: do not add nested cardinality.
                return None
        if total > 0:
            return total
        return None


def _build_candidate_set(tp: type, rng: random.Random, field_name: str) -> list | None:
    """Build a list of unique candidate values for types with known finite cardinality.

    Returns a list of unique candidates if the type has known finite cardinality,
    or None if the cardinality is unknown (fall back to attempt-based generation).

    For types with known finite cardinality, this builds the complete set of
    possible values without calling user-defined __hash__ or __eq__.

    Supported types:
    - bool: [True, False]
    - Literal with safe values: all literal values
    - Enum: all enum members
    - Union of finite Literal/bool/Enum: union of all member sets
    """
    if get_origin(tp) is Annotated:
        base_type, field_config = _unwrap_annotated(tp)
        constraints = field_config.pop(
            "_generation_constraints",
            {},
        )
        compatibility = field_config.pop(
            "_generation_compatibility",
            {},
        )
        field_config = _merge_generation_constraints(
            field_config,
            constraints,
            compatibility=compatibility,
        )
        if base_type is int:
            has_lower = any(field_config.get(name) is not None for name in ("min", "ge", "gt"))
            has_upper = any(field_config.get(name) is not None for name in ("max", "le", "lt"))
            if has_lower and has_upper:
                minimum, maximum = _integer_interval(field_config)
                multiples = field_config.get("multiple_of")
                step = (
                    _common_multiple(
                        multiples if isinstance(multiples, tuple) else (multiples,),
                        field_name=field_name,
                    )
                    if multiples
                    else Fraction(1)
                )
                integer_step = step.numerator
                first = ceil(Fraction(minimum, integer_step))
                last = floor(Fraction(maximum, integer_step))
                if last < first or last - first > 50_000:
                    return [] if last < first else None
                return [index * integer_step for index in range(first, last + 1)]
        tp = base_type

    # Handle bool type
    if tp is bool:
        return [True, False]

    # Handle Literal types
    origin = get_origin(tp)
    if origin is Literal:
        args = get_args(tp)
        values = [v for v in args if v is not ...]
        if not values:
            return None

        # Check if all values are of safe built-in types
        _safe_literal_types = (
            int,
            float,
            complex,
            bool,
            str,
            bytes,
            tuple,
            frozenset,
            range,
            type,
            type(None),
        )
        all_safe = True
        for v in values:
            if type(v) not in _safe_literal_types:
                all_safe = False
                break

        if all_safe:
            # Use pairwise identity+equality (no set/dict.fromkeys())
            unique: list = []
            for v in values:
                is_dup = False
                for u in unique:
                    if u is v or u == v:
                        is_dup = True
                        break
                if not is_dup:
                    unique.append(v)
            return unique

        # Unsafe Literal (custom objects) - return None for fallback
        return None

    # Handle Enum types
    if isinstance(tp, type) and issubclass(tp, Enum):
        try:
            return list(tp)
        except (TypeError, ValueError):
            return None

    # Handle Union of finite types
    origin = get_origin(tp)
    up = getattr(tp, "__origin__", None)
    if origin is Union or up is Union:
        candidates: list = []
        seen: list = []
        for arg in get_args(tp):
            arg_origin = get_origin(arg)
            if arg_origin is Literal:
                for val in get_args(arg):
                    # Check if already in candidates using identity+equality
                    already = False
                    for s in seen:
                        if s is val or s == val:
                            already = True
                            break
                    if not already:
                        seen.append(val)
                        candidates.append(val)
            # Also handle bool | None -> we already handled bool above
            elif arg_origin is bool:
                if True not in candidates:
                    candidates.append(True)
                if False not in candidates:
                    candidates.append(False)
            # For other types, we can't safely determine cardinality
            # fall back to None
        if candidates:
            return candidates

    # Unknown cardinality - fall back to None
    return None


def _max_unique_attempts(target_length: int) -> int:
    """Return the maximum number of attempts for generating unique values.

    Ensures enough attempts are allowed to generate the requested number
    of unique values, accounting for potential collisions.

    Args:
        target_length: The number of unique values needed.

    Returns:
        A positive integer representing the maximum number of attempts.
        The value is at least target_length, with a multiplier to account
        for the probability of generating duplicate values.
    """
    # Use a reasonable multiplier based on target length.
    # The multiplier of 5 accounts for the probability of collisions
    # when generating unique values from a finite cardinality type.
    # The max with 100 ensures a minimum threshold for small targets.
    return max(target_length * 5, 100)


def _get_length(
    config: dict,
    rng: random.Random,
    *,
    max_cardinality: int | None = None,
    field_name: str | None = None,
) -> int:
    """Choose a valid collection length while respecting finite cardinality."""
    minimum = config.get("min_length")
    maximum = config.get("max_length")
    explicit_minimum = minimum is not None

    if minimum is None:
        minimum = 0 if maximum == 0 or max_cardinality == 0 else 1
    if maximum is None:
        maximum = max(5, minimum)

    if max_cardinality is not None:
        if explicit_minimum and minimum > max_cardinality:
            raise ValueError(
                f"min_length {minimum} exceeds the finite cardinality "
                f"{max_cardinality} for collection field '{field_name}'"
            )
        maximum = min(maximum, max_cardinality)
    if minimum > maximum:
        raise ValueError("min_length cannot be greater than max_length")

    return rng.randint(minimum, maximum)


def _get_typed_dict_fields(
    cls: type,
    type_hints: dict[str, Any],
) -> tuple[set[str], set[str], dict[str, type]]:
    """Extract required/optional keys and field types from a TypedDict class.

    Resolved type hints include inherited fields and work with postponed
    annotations; Required and NotRequired override the class total setting.
    """
    Required = getattr(typing, "Required", None)
    NotRequired = getattr(typing, "NotRequired", None)
    if Required is None or NotRequired is None:
        try:
            import typing_extensions

            Required = typing_extensions.Required
            NotRequired = typing_extensions.NotRequired
        except ImportError:
            Required = NotRequired = None

    required_keys: set[str] = set()
    optional_keys: set[str] = set()
    field_types: dict[str, Any] = {}
    declared_required = set(getattr(cls, "__required_keys__", ()))
    declared_optional = set(getattr(cls, "__optional_keys__", ()))

    for name, annotation in type_hints.items():
        origin = get_origin(annotation)
        if origin is Required:
            required_keys.add(name)
            annotation = get_args(annotation)[0]
        elif origin is NotRequired:
            optional_keys.add(name)
            annotation = get_args(annotation)[0]
        elif name in declared_required:
            required_keys.add(name)
        elif name in declared_optional:
            optional_keys.add(name)
        elif getattr(cls, "__total__", True):
            required_keys.add(name)
        else:
            optional_keys.add(name)
        field_types[name] = annotation

    return required_keys, optional_keys, field_types


def _is_typed_dict(cls: type) -> bool:
    """Check if cls is a TypedDict class.

    Uses typing.is_typeddict() for correct detection, distinguishing
    TypedDict from regular classes with annotations.
    """
    if not isinstance(cls, type):
        return False
    return typing.is_typeddict(cls)


def _unwrap_annotated(field_type: type) -> tuple[type, dict]:
    """Unwrap Annotated and collect field and normalized constraints."""
    origin = get_origin(field_type)
    if origin is not Annotated:
        return field_type, {}
    arguments = get_args(field_type)
    config: dict[str, Any] = {}
    normalized_constraints: dict[str, Any] = {}
    compatibility: dict[str, bool] = {}

    for metadata in arguments[1:]:
        if isinstance(metadata, DataclassField):
            field_config = metadata.metadata.get(_METADATA_KEY, {})
            config = {**field_config, **config}
        elif isinstance(metadata, _NormalizedConstraints):
            normalized_constraints = _combine_constraint_maps(
                normalized_constraints,
                metadata.constraints,
            )
            compatibility.update(metadata.compatibility)

    if normalized_constraints:
        config["_generation_constraints"] = normalized_constraints
    if compatibility:
        config["_generation_compatibility"] = compatibility
    return arguments[0], config


def mock(
    cls: type,
    seed: int | None = None,
    *,
    count: int = 1,
    use_faker: bool = False,
    _rng: random.Random | None = None,
    _typed_dict_depth: int = 0,
) -> Any:
    """Generate one mock value or a batch of supported model values."""

    if not isinstance(cls, type):
        raise TypeError("mock() expects a dataclass, TypedDict, or Pydantic v2 BaseModel class")

    if not is_dataclass(cls) and not _is_typed_dict(cls) and not is_pydantic_model(cls):
        raise TypeError("mock() expects a dataclass, TypedDict, or Pydantic v2 BaseModel class")

    if not isinstance(count, int) or isinstance(count, bool):
        raise TypeError("count must be an integer")

    if count <= 0:
        raise ValueError("count must be a positive integer")

    if seed is not None and (not isinstance(seed, int) or isinstance(seed, bool)):
        raise TypeError("seed must be an integer or None")

    if not isinstance(use_faker, bool):
        raise TypeError("use_faker must be a bool")

    if _rng is not None and seed is not None:
        raise ValueError("Cannot specify seed together with internal RNG")

    rng = _rng if _rng is not None else random.Random(seed)

    if count == 1:
        return _generate_instance(
            cls,
            rng,
            use_faker=use_faker,
            _typed_dict_depth=_typed_dict_depth,
        )

    return [
        _generate_instance(
            cls,
            rng,
            use_faker=use_faker,
            _typed_dict_depth=_typed_dict_depth,
        )
        for _ in range(count)
    ]
