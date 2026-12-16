
from copy import deepcopy
from dataclasses import MISSING, field
from math import isfinite
from numbers import Rational, Real
from typing import Any, Callable, Iterable


_METADATA_KEY = "smartmock"


def Field(
    *,
    min: int | float | None = None,
    max: int | float | None = None,
    min_length: int | None = None,
    max_length: int | None = None,
    choices: Iterable[Any] | None = None,
    default: Any = MISSING,
    factory: Callable[[], Any] | None = None,
):
    """Configure smartmock generation for a dataclass field."""

    for name, value in (("min", min), ("max", max)):
        if value is None:
            continue

        if not isinstance(value, Real) or isinstance(value, bool):
            raise TypeError(f"{name} must be a number")

        if not isinstance(value, Rational) and not isfinite(value):
            raise ValueError(f"{name} must be finite")

    if min is not None and max is not None and min > max:
        raise ValueError("min cannot be greater than max")

    for name, value in (
        ("min_length", min_length),
        ("max_length", max_length),
    ):
        if value is not None:
            if not isinstance(value, int) or isinstance(value, bool):
                raise TypeError(f"{name} must be an integer")

            if value < 0:
                raise ValueError(f"{name} cannot be negative")

    if (
        min_length is not None
        and max_length is not None
        and min_length > max_length
    ):
        raise ValueError(
            "min_length cannot be greater than max_length"
        )

    custom_options = sum(
        (
            default is not MISSING,
            factory is not None,
            choices is not None,
        )
    )

    if custom_options > 1:
        raise ValueError(
            "Only one of default, factory or choices can be specified"
        )

    if factory is not None and not callable(factory):
        raise TypeError("factory must be callable")

    config = {
        "min": min,
        "max": max,
        "min_length": min_length,
        "max_length": max_length,
    }

    if default is not MISSING:
        config["default"] = default

    if factory is not None:
        config["factory"] = factory

    if choices is not None:
        if isinstance(choices, (str, bytes)):
            raise TypeError("choices must be an iterable of values")

        choices = tuple(choices)

        if not choices:
            raise ValueError("choices cannot be empty")

        config["choices"] = choices

    metadata = {_METADATA_KEY: config}

    if default is not MISSING:
        if isinstance(default, (dict, list, set, bytearray)):
            return field(
                default_factory=lambda value=default: deepcopy(value),
                metadata=metadata,
            )

        return field(
            default=default,
            metadata=metadata,
        )

    if factory is not None:
        return field(
            default_factory=factory,
            metadata=metadata,
        )

    return field(metadata=metadata)


def get_field_config(dataclass_field) -> dict:
    """Get smartmock configuration from a dataclass field."""

    return dataclass_field.metadata.get(_METADATA_KEY, {})
