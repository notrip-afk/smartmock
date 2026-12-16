
import random
import string
import types
import uuid

from copy import deepcopy
from dataclasses import Field as DataclassField, fields, is_dataclass
from enum import Enum
from math import ceil, floor, inf, isfinite, nextafter
from sys import float_info
from typing import (
    Annotated,
    Any,
    Literal,
    Union,
    get_args,
    get_origin,
    get_type_hints,
    is_typeddict,
)
from uuid import UUID

from smartmock.fields import get_field_config
from smartmock.strategies import StrategyResolver


_MAX_NESTING_DEPTH = 10
_TYPED_DICT_QUALIFIERS = {"Required", "NotRequired"}


def _get_length(
    config: dict,
    rng: random.Random,
    *,
    max_cardinality: int | None = None,
    field_name: str | None = None,
) -> int:
    minimum = config.get("min_length")
    maximum = config.get("max_length")
    explicit_minimum = minimum is not None

    if minimum is None:
        minimum = (
            0
            if maximum == 0 or max_cardinality == 0
            else 1
        )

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
            raise ValueError(
                "min_length cannot be greater than max_length"
            )

    return rng.randint(minimum, maximum)


def _finite_values(field_type: Any) -> set[Any] | None:
    field_type, _ = _unwrap_annotated(field_type)

    if field_type is bool:
        return {False, True}

    if field_type is type(None):
        return {None}

    origin = get_origin(field_type)
    if origin is Literal:
        literal_values = get_args(field_type)
        safe_literal_types = (
            bool,
            int,
            float,
            complex,
            str,
            bytes,
            type(None),
        )
        if not all(
            type(value) in safe_literal_types
            for value in literal_values
        ):
            return None
        return set(literal_values)

    if origin in (Union, types.UnionType):
        values = set()
        for item_type in get_args(field_type):
            item_values = _finite_values(item_type)
            if item_values is None:
                return None
            values.update(item_values)
        return values

    return None


def _finite_cardinality(field_type: Any) -> int | None:
    field_type, _ = _unwrap_annotated(field_type)
    if (
        isinstance(field_type, type)
        and issubclass(field_type, Enum)
    ):
        return len(field_type)

    values = _finite_values(field_type)
    return None if values is None else len(values)


def _max_unique_attempts(target_length: int) -> int:
    """Return a finite attempt limit for unique collection generation."""
    return max(100, target_length * 10)


def _unwrap_annotated(field_type: Any) -> tuple[Any, dict]:
    """Remove Annotated wrappers and collect smartmock Field metadata."""
    config = {}

    while get_origin(field_type) is Annotated:
        args = get_args(field_type)
        field_type = args[0]

        for metadata_item in args[1:]:
            if isinstance(metadata_item, DataclassField):
                metadata_config = metadata_item.metadata.get(
                    "smartmock",
                    {},
                )
                for name, value in metadata_config.items():
                    if (
                        name in {
                            "min",
                            "max",
                            "min_length",
                            "max_length",
                        }
                        and value is None
                    ):
                        continue
                    config[name] = value

    return field_type, config


def _is_typed_dict(field_type: Any) -> bool:
    if not isinstance(field_type, type):
        return False

    if is_typeddict(field_type):
        return True

    return all(
        hasattr(field_type, attribute)
        for attribute in (
            "__required_keys__",
            "__optional_keys__",
            "__total__",
        )
    )


def _unwrap_typed_dict_qualifier(
    field_type: Any,
) -> tuple[Any, bool | None]:
    origin = get_origin(field_type)

    if origin is Annotated:
        args = get_args(field_type)
        inner_type, requiredness = _unwrap_typed_dict_qualifier(args[0])

        if requiredness is None:
            return field_type, None

        return Annotated[(inner_type, *args[1:])], requiredness

    origin_name = getattr(origin, "__name__", None)
    origin_module = getattr(origin, "__module__", "")

    if (
        origin_name in _TYPED_DICT_QUALIFIERS
        and origin_module.split(".", maxsplit=1)[0]
        in {"typing", "typing_extensions"}
    ):
        args = get_args(field_type)

        if len(args) == 1:
            inner_type, _ = _unwrap_typed_dict_qualifier(args[0])
            return inner_type, origin_name == "Required"

    return field_type, None


def _get_typed_dict_fields(
    cls: type,
    type_hints: dict[str, Any],
) -> tuple[set[str], set[str], dict[str, Any]]:
    required_keys = set(getattr(cls, "__required_keys__", ()))
    optional_keys = set(getattr(cls, "__optional_keys__", ()))
    field_types = {}

    for field_name, annotation in type_hints.items():
        field_type, requiredness = _unwrap_typed_dict_qualifier(
            annotation
        )
        field_types[field_name] = field_type

        if requiredness is True:
            required_keys.add(field_name)
            optional_keys.discard(field_name)
        elif requiredness is False:
            required_keys.discard(field_name)
            optional_keys.add(field_name)
        elif (
            field_name not in required_keys
            and field_name not in optional_keys
        ):
            if getattr(cls, "__total__", True):
                required_keys.add(field_name)
            else:
                optional_keys.add(field_name)

    return required_keys, optional_keys, field_types


def _validate_field_config(field_name: str, field_type: Any, config: dict):
    """Validate Field constraints against the annotated Python type."""

    numeric_constraints = {
        name
        for name in ("min", "max")
        if config.get(name) is not None
    }
    length_constraints = {
        name
        for name in ("min_length", "max_length")
        if config.get(name) is not None
    }

    if not numeric_constraints and not length_constraints:
        return

    origin = get_origin(field_type)
    args = get_args(field_type)

    if origin in (Union, types.UnionType):
        field_types = [
            arg for arg in args
            if arg is not type(None)
        ]
    else:
        field_types = [field_type]

    if not field_types:
        raise TypeError(
            f"Field '{field_name}' has no compatible type"
        )

    for item_type in field_types:
        item_type, _ = _unwrap_annotated(item_type)
        item_origin = get_origin(item_type)

        if numeric_constraints:
            if item_type not in (int, float):
                raise TypeError(
                    f"Field '{field_name}': min/max constraints "
                    f"require int or float, got {item_type!r}"
                )

        if length_constraints:
            supported_length_types = (
                str,
                list,
                dict,
                tuple,
                set,
            )

            if (
                item_type not in supported_length_types
                and item_origin not in (
                    list,
                    dict,
                    tuple,
                    set,
                )
            ):
                raise TypeError(
                    f"Field '{field_name}': min_length/max_length "
                    f"constraints are not supported for {item_type!r}"
                )


def _generate_constrained_number(
    field_type: type,
    config: dict,
    rng: random.Random,
) -> int | float:
    if field_type is int:
        default_minimum, default_maximum = 18, 100
        span = default_maximum - default_minimum
        has_minimum = config.get("min") is not None
        has_maximum = config.get("max") is not None

        minimum = (
            _integer_bound(config["min"], lower=True)
            if has_minimum
            else default_minimum
        )
        maximum = (
            _integer_bound(config["max"], lower=False)
            if has_maximum
            else default_maximum
        )

        if minimum > maximum:
            if has_minimum and not has_maximum:
                maximum = minimum + span
            elif has_maximum and not has_minimum:
                minimum = maximum - span
            else:
                raise ValueError("min cannot be greater than max")

        return rng.randint(minimum, maximum)

    default_minimum, default_maximum = 1.0, 1000.0
    span = default_maximum - default_minimum
    has_minimum = config.get("min") is not None
    has_maximum = config.get("max") is not None

    minimum = (
        _float_bound(config["min"], lower=True)
        if has_minimum
        else default_minimum
    )
    maximum = (
        _float_bound(config["max"], lower=False)
        if has_maximum
        else default_maximum
    )

    if minimum > maximum:
        if has_minimum and not has_maximum:
            candidate_maximum = minimum + span
            maximum = (
                candidate_maximum
                if isfinite(candidate_maximum)
                else minimum
            )
        elif has_maximum and not has_minimum:
            candidate_minimum = maximum - span
            minimum = (
                candidate_minimum
                if isfinite(candidate_minimum)
                else maximum
            )
        else:
            raise ValueError("min cannot be greater than max")

    if minimum > maximum:
        raise ValueError(
            "The numeric range contains no representable float values"
        )

    fraction = rng.random()
    value = minimum * (1.0 - fraction) + maximum * fraction

    if value < minimum:
        return minimum
    if value > maximum:
        return maximum
    return value


def _integer_bound(value: Any, *, lower: bool) -> int:
    if isinstance(value, bool):
        raise ValueError("Integer fields require numeric min/max values")

    if isinstance(value, float) and not isfinite(value):
        raise ValueError("Numeric bounds must be finite")

    try:
        integer_value = ceil(value) if lower else floor(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(
            "Integer fields require numeric min/max values"
        ) from exc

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

        raise ValueError(
            "Float bounds must be finite and representable"
        ) from exc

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
    field_config = dict(config or {})

    for constraint in ("min", "max", "min_length", "max_length"):
        if field_config.get(constraint) is None:
            field_config.pop(constraint, None)

    config = {**annotated_config, **field_config}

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
        non_none_types = [
            arg for arg in args
            if arg is not type(None)
        ]

        if len(non_none_types) < len(args):
            if rng.random() < 0.2:
                return None

        if not non_none_types:
            raise TypeError(
                f"Union must contain at least one non-None type: {field_type}"
            )

        selected_type = rng.choice(non_none_types)

        return generate_value(
            field_name,
            selected_type,
            rng,
            config,
            use_faker=use_faker,
            _typed_dict_depth=_typed_dict_depth,
        )

    if field_type in (int, float) and (
        config.get("min") is not None
        or config.get("max") is not None
    ):
        return _generate_constrained_number(
            field_type,
            config,
            rng,
        )

    if field_type is str and (
        config.get("min_length") is not None
        or config.get("max_length") is not None
    ):
        length = _get_length(config, rng)
        return "".join(
            rng.choices(string.ascii_letters, k=length)
        )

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
        target_length = _get_length(
            config,
            rng,
            max_cardinality=_finite_cardinality(key_type),
            field_name=field_name,
        )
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

        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(
                generate_value(
                    field_name,
                    args[0],
                    rng,
                    use_faker=use_faker,
                    _typed_dict_depth=_typed_dict_depth,
                )
                for _ in range(_get_length(config, rng))
            )

        if (
            config.get("min_length") is not None
            or config.get("max_length") is not None
        ):
            length = len(args)
            minimum = config.get("min_length", 0)
            maximum = config.get("max_length", length)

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

    if origin is set:
        if len(args) != 1:
            raise TypeError("Set must specify its element type")

        target_length = _get_length(
            config,
            rng,
            max_cardinality=_finite_cardinality(args[0]),
            field_name=field_name,
        )
        result = set()

        max_attempts = _max_unique_attempts(target_length)
        attempts = 0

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

        return result

    is_enum_type = (
        isinstance(field_type, type)
        and issubclass(field_type, Enum)
    )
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

    if is_enum_type:
        return rng.choice(list(field_type))

    if (
        isinstance(field_type, type)
        and is_dataclass(field_type)
    ):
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
    if _typed_dict_depth >= _MAX_NESTING_DEPTH:
        class_kind = "TypedDict" if typed_dict_class else "dataclass"
        raise ValueError(
            f"Maximum {class_kind} nesting depth "
            f"({_MAX_NESTING_DEPTH}) exceeded for {cls.__name__}"
        )

    current_depth = _typed_dict_depth + 1
    if typed_dict_class:
        type_hints = get_type_hints(cls, include_extras=True)
        required_keys, optional_keys, field_types = (
            _get_typed_dict_fields(cls, type_hints)
        )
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


def mock(
    cls: type,
    seed: int | None = None,
    *,
    count: int = 1,
    use_faker: bool = False,
    _rng: random.Random | None = None,
    _typed_dict_depth: int = 0,
) -> Any:
    """Generate one mock value or a batch of dataclass/TypedDict values."""

    if not isinstance(cls, type):
        raise TypeError(
            "mock() expects a dataclass or TypedDict class"
        )

    if not is_dataclass(cls) and not _is_typed_dict(cls):
        raise TypeError(
            "mock() expects a dataclass or TypedDict class"
        )

    if not isinstance(count, int) or isinstance(count, bool):
        raise TypeError("count must be an integer")

    if count <= 0:
        raise ValueError("count must be a positive integer")

    if seed is not None and (
        not isinstance(seed, int) or isinstance(seed, bool)
    ):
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
