import re
import types
from collections.abc import Mapping
from dataclasses import Field as DataclassField
from decimal import Decimal
from inspect import signature
from math import isfinite, isnan
from typing import (
    Annotated,
    Any,
    ForwardRef,
    Literal,
    Union,
    get_args,
    get_origin,
)

_FIELD_CONSTRAINTS = (
    "ge",
    "gt",
    "le",
    "lt",
    "multiple_of",
    "min_length",
    "max_length",
    "pattern",
    "max_digits",
    "decimal_places",
)


class _NormalizedConstraints:
    """Internal annotation metadata with normalized Pydantic constraints."""

    __slots__ = ("constraints", "compatibility")

    def __init__(
        self,
        constraints: dict[str, Any],
        compatibility: dict[str, bool] | None = None,
    ) -> None:
        self.constraints = dict(constraints)
        self.compatibility = dict(compatibility or {})


def _is_pydantic_field_info(value: Any) -> bool:
    value_type = type(value)
    return (
        value_type.__name__ == "FieldInfo"
        and value_type.__module__.startswith("pydantic")
        and hasattr(value, "metadata")
    )


def _collect_nested_metadata(
    items: Any,
) -> tuple[list[DataclassField], list[Any]]:
    dataclass_fields: list[DataclassField] = []
    constraint_sources: list[Any] = []

    for item in items:
        if item is None:
            continue

        if isinstance(item, DataclassField):
            dataclass_fields.append(item)
            continue

        if get_origin(item) is Annotated:
            nested_fields, nested_sources = _collect_nested_metadata(get_args(item)[1:])
            dataclass_fields.extend(nested_fields)
            constraint_sources.extend(nested_sources)
            continue

        if _is_pydantic_field_info(item):
            constraint_sources.append(item)
            nested_fields, nested_sources = _collect_nested_metadata(
                getattr(item, "metadata", ()) or ()
            )
            dataclass_fields.extend(nested_fields)
            constraint_sources.extend(nested_sources)
            continue

        constraint_sources.append(item)

    return dataclass_fields, constraint_sources


def _transform_annotation(
    annotation: Any,
    model: type,
    field_name: str,
) -> Any:
    origin = get_origin(annotation)

    if origin is Annotated:
        arguments = get_args(annotation)
        base_annotation = arguments[0]
        transformed_base = _transform_annotation(
            base_annotation,
            model,
            field_name,
        )
        dataclass_fields, sources = _collect_nested_metadata(arguments[1:])
        constraints, compatibility = _normalize_constraints(
            model,
            field_name,
            sources,
            annotation=base_annotation,
        )
        new_metadata: list[Any] = list(dataclass_fields)
        if constraints or compatibility:
            new_metadata.append(_NormalizedConstraints(constraints, compatibility))
        if not new_metadata:
            return transformed_base
        return Annotated[(transformed_base, *new_metadata)]

    if origin in (Union, types.UnionType):
        arguments = get_args(annotation)
        transformed = tuple(
            _transform_annotation(argument, model, field_name) for argument in arguments
        )
        if transformed == arguments:
            return annotation
        return Union[transformed]

    if origin in (list, dict, set, tuple, frozenset):
        arguments = get_args(annotation)
        transformed = tuple(
            argument if argument is Ellipsis else _transform_annotation(argument, model, field_name)
            for argument in arguments
        )
        if transformed == arguments:
            return annotation
        generic_origin: Any = origin
        return generic_origin[transformed]

    return annotation


def is_pydantic_model(model: Any) -> bool:
    """Return whether a class is a Pydantic v2 BaseModel subclass."""
    if (
        not isinstance(model, type)
        or not isinstance(getattr(model, "model_fields", None), Mapping)
        or not callable(getattr(model, "model_validate", None))
    ):
        return False

    return any(
        base.__name__ == "BaseModel"
        and base.__module__ == "pydantic.main"
        and isinstance(getattr(base, "model_fields", None), Mapping)
        and callable(getattr(base, "model_validate", None))
        for base in model.__mro__
    )


def get_model_fields(model: type) -> Mapping[str, Any]:
    """Return Pydantic v2 field metadata."""
    model_fields = getattr(model, "model_fields", None)
    if not isinstance(model_fields, Mapping):
        raise TypeError(f"{model.__name__} does not expose Pydantic v2 model_fields")
    return model_fields


def get_field_annotation(
    model: type,
    field_name: str,
    field_info: Any,
) -> Any:
    """Return the resolved public field annotation and smartmock metadata."""
    annotation = getattr(field_info, "annotation", None)
    if annotation is None:
        raise ValueError(
            f"Pydantic model '{model.__name__}' field '{field_name}': Unable to resolve its type"
        )

    if _contains_forward_reference(annotation):
        raise ValueError(
            f"Pydantic model '{model.__name__}' field '{field_name}': "
            f"Unable to resolve type annotation {annotation!r}"
        )

    annotation = _transform_annotation(annotation, model, field_name)

    metadata, _ = _collect_nested_metadata(getattr(field_info, "metadata", ()) or ())
    if metadata:
        annotation = Annotated[(annotation, *metadata)]

    return annotation


def _contains_forward_reference(annotation: Any) -> bool:
    if isinstance(annotation, (str, ForwardRef)):
        return True

    origin = get_origin(annotation)
    if origin is Literal:
        return False

    arguments = get_args(annotation)
    if origin is Annotated:
        arguments = arguments[:1]

    return any(_contains_forward_reference(argument) for argument in arguments)


def get_field_config(
    model: type,
    field_name: str,
    field_info: Any,
) -> dict[str, Any]:
    """Return generation settings represented by a Pydantic field."""
    is_required = getattr(field_info, "is_required", None)
    if not callable(is_required):
        raise TypeError(f"Unsupported field metadata for {model.__name__}.{field_name}")

    config = {}

    if not is_required():
        default_factory = getattr(field_info, "default_factory", None)
        if default_factory is not None:
            takes_validated_data = getattr(
                field_info,
                "default_factory_takes_validated_data",
                None,
            )
            if takes_validated_data is True:
                raise ValueError(
                    f"Pydantic model '{model.__name__}' field "
                    f"'{field_name}' uses a default_factory that requires "
                    "validated data; this is not supported"
                )

            if takes_validated_data is None:
                try:
                    factory_signature = signature(default_factory)
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"Cannot determine whether default_factory for "
                        f"Pydantic model '{model.__name__}' field "
                        f"'{field_name}' requires validated data"
                    ) from exc

                try:
                    factory_signature.bind()
                except TypeError as exc:
                    raise ValueError(
                        f"Pydantic model '{model.__name__}' field "
                        f"'{field_name}' uses a default_factory that "
                        "requires validated data; this is not supported"
                    ) from exc

            config["factory"] = default_factory
        else:
            config["default"] = field_info.default

    constraints, compatibility = _get_field_constraints(
        model,
        field_name,
        field_info,
    )
    if constraints:
        config["_generation_constraints"] = constraints
    if compatibility:
        config["_generation_compatibility"] = compatibility

    return config


def _annotation_contains_tuple(annotation: Any) -> bool:
    origin = get_origin(annotation)
    if origin is tuple:
        return True

    if origin is Annotated:
        arguments = get_args(annotation)
        return bool(arguments) and _annotation_contains_tuple(arguments[0])

    if origin in (Union, types.UnionType):
        return any(
            _annotation_contains_tuple(argument)
            for argument in get_args(annotation)
            if argument is not type(None)
        )
    return False


def _annotation_contains_float(annotation: Any) -> bool:
    origin = get_origin(annotation)

    if origin is Annotated:
        arguments = get_args(annotation)
        return bool(arguments) and _annotation_contains_float(arguments[0])

    if origin in (Union, types.UnionType):
        return any(
            _annotation_contains_float(argument)
            for argument in get_args(annotation)
            if argument is not type(None)
        )

    return annotation is float


def _annotation_contains_decimal(annotation: Any) -> bool:
    origin = get_origin(annotation)

    if origin is Annotated:
        arguments = get_args(annotation)
        return bool(arguments) and _annotation_contains_decimal(arguments[0])

    if origin in (Union, types.UnionType):
        return any(
            _annotation_contains_decimal(argument)
            for argument in get_args(annotation)
            if argument is not type(None)
        )

    return annotation is Decimal


def _is_pydantic_20() -> bool:
    import pydantic

    version_parts = getattr(pydantic, "__version__", "").split(".")
    return version_parts[:2] == ["2", "0"]


def _get_field_constraints(
    model: type,
    field_name: str,
    field_info: Any,
) -> tuple[dict[str, Any], dict[str, bool]]:
    _, sources = _collect_nested_metadata((field_info,))
    return _normalize_constraints(
        model,
        field_name,
        sources,
        annotation=getattr(field_info, "annotation", None),
    )


def _metadata_attributes(source: Any) -> dict[str, Any]:
    """Return instance attributes for slot-based or dict-based metadata."""
    attributes: dict[str, Any] = {}
    source_type = type(source)

    for klass in getattr(source_type, "__mro__", ()):
        slots = getattr(klass, "__slots__", ())
        if isinstance(slots, str):
            slots = (slots,)
        for slot in slots:
            if slot in {"__dict__", "__weakref__"}:
                continue
            try:
                attributes[slot] = getattr(source, slot)
            except AttributeError:
                pass

    instance_dict = getattr(source, "__dict__", None)
    if isinstance(instance_dict, dict):
        attributes.update(instance_dict)

    return attributes


def _check_unsupported_metadata(
    model: type,
    field_name: str,
    source: Any,
    found_supported_constraint: bool,
) -> None:
    source_type = type(source)
    module = source_type.__module__
    name = source_type.__name__

    def fail(detail: str) -> None:
        raise ValueError(
            f"Pydantic model '{model.__name__}' field "
            f"'{field_name}' uses unsupported constraint metadata "
            f"{detail}"
        )

    if isinstance(source, type):
        # Class-style metadata such as `SkipValidation` does not carry
        # instance constraints; generated native values remain valid.
        return

    if module == "annotated_types":
        attributes = _metadata_attributes(source)
        unknown = [
            key
            for key, value in attributes.items()
            if key not in _FIELD_CONSTRAINTS and value not in (None, False)
        ]
        if unknown:
            fail(f"{name}({', '.join(unknown)})")
        if (
            attributes
            and not found_supported_constraint
            and not any(value not in (None, False) for value in attributes.values())
        ):
            # Constraints such as `Interval()` with every option unset
            # are explicit no-ops.
            return
        if attributes and not attributes.keys() & set(_FIELD_CONSTRAINTS):
            fail(name)
        return

    if module.startswith("pydantic.types"):
        # Type-aware generation already produces native values, so `Strict`
        # and `AllowInfNan` do not require additional generation work.
        if name in ("Strict", "AllowInfNan"):
            return

        attributes = _metadata_attributes(source)
        if name == "StringConstraints":
            unsupported = [
                option
                for option, value in attributes.items()
                if option
                not in {
                    "min_length",
                    "max_length",
                    "pattern",
                    "strict",
                }
                and value not in (None, False)
            ]
            if unsupported:
                options = ", ".join(sorted(unsupported))
                fail(f"StringConstraints({options})")
            return

        unknown = [
            key
            for key, value in attributes.items()
            if key not in _FIELD_CONSTRAINTS and value not in (None, False)
        ]
        if unknown:
            fail(f"{name}({', '.join(unknown)})")
        if (
            attributes
            and not found_supported_constraint
            and any(value not in (None, False) for value in attributes.values())
        ):
            fail(name)
        return

    if module.startswith("pydantic."):
        attributes = _metadata_attributes(source)
        unknown = [
            key
            for key, value in attributes.items()
            if key not in _FIELD_CONSTRAINTS and value not in (None, False)
        ]
        if unknown:
            fail(f"{name}({', '.join(unknown)})")
        if (
            attributes
            and not found_supported_constraint
            and any(value not in (None, False) for value in attributes.values())
        ):
            fail(name)


def _normalize_constraints(
    model: type,
    field_name: str,
    sources: Any,
    *,
    annotation: Any,
) -> tuple[dict[str, Any], dict[str, bool]]:
    values: dict[str, list[Any]] = {name: [] for name in _FIELD_CONSTRAINTS}

    for source in sources:
        if source is None or isinstance(source, DataclassField):
            continue

        found_supported_constraint = False
        for name in _FIELD_CONSTRAINTS:
            value = getattr(source, name, None)
            if value is not None:
                values[name].append(value)
                found_supported_constraint = True

        if not _is_pydantic_field_info(source):
            _check_unsupported_metadata(
                model,
                field_name,
                source,
                found_supported_constraint,
            )

    for name in ("ge", "gt", "le", "lt", "multiple_of"):
        for value in values[name]:
            _validate_numeric_constraint(
                model,
                field_name,
                name,
                value,
            )

    for name in ("min_length", "max_length", "max_digits", "decimal_places"):
        for value in values[name]:
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(
                    f"Pydantic model '{model.__name__}' field "
                    f"'{field_name}' has invalid {name} constraint "
                    f"{value!r}"
                )

    allows_float = _annotation_contains_float(annotation)
    allows_decimal = _annotation_contains_decimal(annotation)
    for name in ("ge", "gt", "le", "lt"):
        filtered_bounds = []
        for value in values[name]:
            if isinstance(value, float) and not isfinite(value):
                if not allows_float:
                    raise ValueError(
                        f"Pydantic model '{model.__name__}' field "
                        f"'{field_name}' has non-finite {name} constraint"
                    )
                is_lower = name in ("ge", "gt")
                if is_lower and value < 0 or not is_lower and value > 0:
                    continue
                raise ValueError(
                    f"Pydantic model '{model.__name__}' field "
                    f"'{field_name}' constraints require a non-finite "
                    "value, which smartmock does not generate"
                )
            if isinstance(value, Decimal) and not value.is_finite():
                if not allows_decimal:
                    raise ValueError(
                        f"Pydantic model '{model.__name__}' field "
                        f"'{field_name}' has non-finite {name} constraint"
                    )
                is_lower = name in ("ge", "gt")
                if is_lower and value < 0 or not is_lower and value > 0:
                    continue
                raise ValueError(
                    f"Pydantic model '{model.__name__}' field "
                    f"'{field_name}' constraints require a non-finite "
                    "value, which smartmock does not generate"
                )
            filtered_bounds.append(value)
        values[name] = filtered_bounds

    lower_bounds = [
        (value, strict) for name, strict in (("ge", False), ("gt", True)) for value in values[name]
    ]
    upper_bounds = [
        (value, strict) for name, strict in (("le", False), ("lt", True)) for value in values[name]
    ]
    if lower_bounds and upper_bounds:
        lower = max(value for value, _ in lower_bounds)
        upper = min(value for value, _ in upper_bounds)
        lower_is_strict = any(strict and value == lower for value, strict in lower_bounds)
        upper_is_strict = any(strict and value == upper for value, strict in upper_bounds)
        if lower > upper or (lower == upper and (lower_is_strict or upper_is_strict)):
            raise ValueError(
                f"Pydantic model '{model.__name__}' field "
                f"'{field_name}' has contradictory numeric constraints"
            )

    minimum_length = max(values["min_length"], default=None)
    maximum_length = min(values["max_length"], default=None)
    if (
        minimum_length is not None
        and maximum_length is not None
        and minimum_length > maximum_length
    ):
        raise ValueError(
            f"Pydantic model '{model.__name__}' field '{field_name}' "
            "has contradictory min_length and max_length constraints"
        )

    patterns = []
    for value in values["pattern"]:
        if isinstance(value, re.Pattern):
            if value.flags & ~re.UNICODE:
                raise ValueError(
                    f"Pydantic model '{model.__name__}' field "
                    f"'{field_name}' uses unsupported regex flags"
                )
            value = value.pattern
        if not isinstance(value, str):
            raise ValueError(
                f"Pydantic model '{model.__name__}' field "
                f"'{field_name}' has an unsupported pattern value "
                f"{value!r}"
            )
        if value not in patterns:
            patterns.append(value)
    if len(patterns) > 1:
        raise ValueError(
            f"Pydantic model '{model.__name__}' field '{field_name}' "
            "uses multiple distinct patterns; pattern intersections "
            "are not supported"
        )

    normalized = {}
    for name in ("ge", "gt"):
        if values[name]:
            normalized[name] = max(values[name])
    for name in ("le", "lt"):
        if values[name]:
            normalized[name] = min(values[name])
    if values["multiple_of"]:
        normalized["multiple_of"] = tuple(dict.fromkeys(values["multiple_of"]))
    if minimum_length is not None:
        normalized["min_length"] = minimum_length
    if maximum_length is not None:
        normalized["max_length"] = maximum_length
    if patterns:
        normalized["pattern"] = patterns[0]
    if values["max_digits"]:
        normalized["max_digits"] = min(values["max_digits"])
    if values["decimal_places"]:
        normalized["decimal_places"] = min(values["decimal_places"])

    compatibility: dict[str, bool] = {}
    if normalized and _is_pydantic_20():
        if (
            "max_digits" in normalized
            and "decimal_places" in normalized
            and normalized["decimal_places"] > normalized["max_digits"]
        ):
            raise ValueError(
                f"Pydantic model '{model.__name__}' field "
                f"'{field_name}' uses decimal_places greater than "
                "max_digits, which Pydantic 2.0 cannot validate"
            )
        if (
            normalized.get("max_digits") is not None
            and normalized.get("decimal_places") is not None
            and normalized["max_digits"] == normalized["decimal_places"]
        ):
            # Pydantic 2.0 counts every zero Decimal as having one whole
            # digit, so with no whole digits allowed only non-zero values
            # can validate.
            compatibility["decimal_nonzero"] = True
        if "pattern" in normalized and ("min_length" in normalized or "max_length" in normalized):
            # Pydantic 2.0 measures string length in UTF-8 bytes, so a
            # Unicode character could satisfy Python character counts while
            # exceeding the declared Pydantic length bound.
            compatibility["ascii_pattern_only"] = True
        if "max_length" in normalized and _annotation_contains_tuple(annotation):
            compatibility["tuple_max_length_exclusive"] = True
        if "multiple_of" in normalized and _annotation_contains_float(annotation):
            # Pydantic 2.0 rejects every negative float multiple_of value.
            compatibility["non_negative_float_multiple_of"] = True
        if (
            "multiple_of" in normalized
            and _annotation_contains_decimal(annotation)
            and any(isinstance(value, float) for value in normalized["multiple_of"])
        ):
            raise ValueError(
                f"Pydantic model '{model.__name__}' field "
                f"'{field_name}' uses a float multiple_of for Decimal, "
                "which Pydantic 2.0 cannot validate"
            )
        if _annotation_contains_decimal(annotation):
            # Pydantic 2.0 compares Decimal values directly against exact
            # binary float bounds. Use those exact values for witnesses.
            for name in ("ge", "gt", "le", "lt"):
                value = normalized.get(name)
                if isinstance(value, float):
                    normalized[name] = Decimal.from_float(value)

    return normalized, compatibility


def _validate_numeric_constraint(
    model: type,
    field_name: str,
    name: str,
    value: Any,
) -> None:
    if isinstance(value, bool) or not isinstance(
        value,
        (int, float, Decimal),
    ):
        raise ValueError(
            f"Pydantic model '{model.__name__}' field "
            f"'{field_name}' has invalid {name} constraint "
            f"{value!r}"
        )

    if isinstance(value, float) and not isfinite(value):
        if name == "multiple_of" or isnan(value):
            raise ValueError(
                f"Pydantic model '{model.__name__}' field "
                f"'{field_name}' has non-finite {name} constraint"
            )
        return

    if isinstance(value, Decimal) and not value.is_finite():
        if name == "multiple_of" or value.is_nan():
            raise ValueError(
                f"Pydantic model '{model.__name__}' field "
                f"'{field_name}' has non-finite {name} constraint"
            )
        return

    if name == "multiple_of" and value <= 0:
        raise ValueError(
            f"Pydantic model '{model.__name__}' field "
            f"'{field_name}' requires multiple_of to be positive"
        )


def get_input_field_name(
    model: type,
    field_name: str,
    field_info: Any,
) -> str:
    """Resolve the input key needed to validate a Pydantic model."""
    validation_alias = getattr(field_info, "validation_alias", None)
    alias = getattr(field_info, "alias", None)

    model_config = getattr(model, "model_config", {})
    if not isinstance(model_config, Mapping):
        model_config = {}

    from pydantic import ConfigDict

    config_fields = getattr(ConfigDict, "__annotations__", {})
    supports_validate_by_alias = "validate_by_alias" in config_fields
    supports_validate_by_name = "validate_by_name" in config_fields

    validate_by_alias = (
        model_config.get("validate_by_alias", True) if supports_validate_by_alias else True
    )
    validate_by_name = (
        model_config.get(
            "validate_by_name",
            model_config.get("populate_by_name", False),
        )
        if supports_validate_by_name
        else model_config.get("populate_by_name", False)
    )

    if validate_by_alias:
        if isinstance(validation_alias, str):
            return validation_alias

        if validation_alias is not None:
            if validate_by_name:
                return field_name
            raise ValueError(
                f"Pydantic model '{model.__name__}' field "
                f"'{field_name}' uses an unsupported validation alias; "
                "only string aliases are supported"
            )

        if isinstance(alias, str):
            return alias

        if alias is not None:
            if validate_by_name:
                return field_name
            raise ValueError(
                f"Pydantic model '{model.__name__}' field "
                f"'{field_name}' uses an unsupported alias; "
                "only string aliases are supported"
            )

        return field_name

    if validate_by_name:
        return field_name

    if validation_alias is not None or alias is not None:
        raise ValueError(
            f"Pydantic model '{model.__name__}' field '{field_name}' "
            "cannot be populated: both alias and field-name validation "
            "are disabled"
        )

    return field_name


def validate_model(model: type, values: dict[str, Any]) -> Any:
    """Validate generated input using Pydantic's public model_validate API."""
    from pydantic import ValidationError

    try:
        return model.model_validate(values)
    except ValidationError as exc:
        fields = sorted(
            {".".join(str(part) for part in error.get("loc", ())) for error in exc.errors()}
        )
        field_context = f" for field(s) {', '.join(fields)}" if fields else ""
        raise ValueError(
            f"Generated values failed validation for Pydantic model "
            f"'{model.__name__}'{field_context}: {exc}"
        ) from exc
