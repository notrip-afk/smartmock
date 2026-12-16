
import random
import string
import types
import uuid

from copy import deepcopy
from dataclasses import Field as DataclassField, fields, is_dataclass
from enum import Enum
from typing import Annotated, Any, Union, get_args, get_origin, get_type_hints
from uuid import UUID

from smartmock.fields import get_field_config
from smartmock.strategies import StrategyResolver


def _get_length(config: dict, rng: random.Random) -> int:
    minimum = config.get("min_length")
    maximum = config.get("max_length")

    if minimum is None:
        minimum = 0 if maximum == 0 else 1

    if maximum is None:
        maximum = max(5, minimum)

    return rng.randint(minimum, maximum)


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
                config.update(
                    metadata_item.metadata.get("smartmock", {})
                )

    return field_type, config


def _generate_constrained_number(
    field_type: type,
    config: dict,
    rng: random.Random,
) -> int | float:
    minimum = config.get("min")
    maximum = config.get("max")

    if minimum is None:
        minimum = 18 if field_type is int else 1.0

    if maximum is None:
        maximum = 100 if field_type is int else 1000.0

    if field_type is int:
        if (
            not float(minimum).is_integer()
            or not float(maximum).is_integer()
        ):
            raise ValueError(
                "Integer fields require integer min/max values"
            )

        return rng.randint(int(minimum), int(maximum))

    return rng.uniform(float(minimum), float(maximum))


def generate_value(
    field_name: str,
    field_type: Any,
    rng: random.Random,
    config: dict | None = None,
) -> Any:
    """Generate a value based on its Python type and field configuration."""

    field_type, annotated_config = _unwrap_annotated(field_type)
    config = {**annotated_config, **(config or {})}

    if "default" in config:
        return deepcopy(config["default"])

    if "factory" in config:
        return config["factory"]()

    if "choices" in config:
        return rng.choice(config["choices"])

    origin = get_origin(field_type)
    args = get_args(field_type)

    if origin in (Union, types.UnionType) and type(None) in args:
        if rng.random() < 0.2:
            return None

        non_none_types = [
            arg for arg in args
            if arg is not type(None)
        ]

        if len(non_none_types) != 1:
            raise TypeError(
                f"Unsupported Optional: {field_type}"
            )

        return generate_value(
            field_name,
            non_none_types[0],
            rng,
            config,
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
            generate_value(field_name, args[0], rng)
            for _ in range(_get_length(config, rng))
        ]

    if origin is dict:
        if len(args) != 2:
            raise TypeError("Dict must specify key and value types")

        key_type, value_type = args
        target_length = _get_length(config, rng)
        result = {}

        max_attempts = _max_unique_attempts(target_length)
        attempts = 0

        while len(result) < target_length and attempts < max_attempts:
            attempts += 1
            key = generate_value("key", key_type, rng)

            try:
                hash(key)
            except TypeError as exc:
                raise TypeError(
                    f"Generated key for dict field '{field_name}' must be hashable"
                ) from exc

            if key in result:
                continue

            value = generate_value(field_name, value_type, rng)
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
                generate_value(field_name, args[0], rng)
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
            generate_value(field_name, item_type, rng)
            for item_type in args
        )

    if origin is set:
        if len(args) != 1:
            raise TypeError("Set must specify its element type")

        target_length = _get_length(config, rng)
        result = set()

        max_attempts = _max_unique_attempts(target_length)
        attempts = 0

        while len(result) < target_length and attempts < max_attempts:
            attempts += 1
            value = generate_value(field_name, args[0], rng)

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

    if field_type is UUID:
        return uuid.UUID(
            int=rng.getrandbits(128),
            version=4,
        )

    if (
        isinstance(field_type, type)
        and issubclass(field_type, Enum)
    ):
        return rng.choice(list(field_type))

    if (
        isinstance(field_type, type)
        and is_dataclass(field_type)
    ):
        return mock(field_type, _rng=rng)

    strategy = StrategyResolver.resolve(field_name, field_type)
    return strategy.generate(rng)


def mock(
    cls: type,
    seed: int | None = None,
    *,
    _rng: random.Random | None = None,
) -> Any:
    """Generate an instance of a dataclass with mock data."""

    if not isinstance(cls, type) or not is_dataclass(cls):
        raise TypeError("mock() expects a dataclass class")

    if _rng is not None and seed is not None:
        raise ValueError("Cannot specify seed together with internal RNG")

    rng = _rng if _rng is not None else random.Random(seed)

    type_hints = get_type_hints(cls, include_extras=True)
    values = {}

    for dataclass_field in fields(cls):
        # init=False fields are managed by the dataclass itself.
        # They may have defaults or be initialized in __post_init__.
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
        )

    return cls(**values)
