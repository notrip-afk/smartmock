
# smartmock

**Type-aware test data generation for dataclasses, `TypedDict`, and Pydantic
v2 models.**

`smartmock` generates test data from Python annotations and field names. It
supports dataclasses, `TypedDict`, optional Pydantic v2 models, custom
strategies, seeded batches, and optional Faker-backed strings.

## Features

- Automatic mock generation for dataclasses and `TypedDict`.
- Optional Pydantic v2 model generation with constraint-aware values.
- Type-aware generation for common Python types.
- Batch generation with one reproducible RNG per call.
- Smart field-name recognition (`name`, `email`, `age`, `id`).
- Optional Faker-backed generation for common personal and contact fields.
- Reproducible results with a random seed.
- Support for nested dataclasses, `TypedDict`, and Pydantic models.
- Support for collections: `list`, `dict`, `set`, `frozenset`, and `tuple`.
- Support for `UUID` and `Enum`.
- Support for `datetime.date`, `datetime.datetime`, and `datetime.time`.
- Support for `bytes`, `bytearray`, `Any`, `Literal`, `Union`, and optional types.
- Field constraints using `Field`.
- Field constraints using `typing.Annotated`.
- Extensible field- and type-specific generation strategies.
- No required third-party runtime dependencies; Pydantic and Faker are
  optional extras.

## Requirements

- Python 3.10+
- No required third-party runtime dependencies. Pydantic v2 and Faker are
  optional.

## Installation

Clone the repository:

```bash
git clone https://github.com/notrip-afk/smartmock.git
cd smartmock
```

Install the package:

```bash
python -m pip install .
```

For development:

```bash
python -m pip install -e ".[dev]"
```

For optional Faker-backed values:

```bash
python -m pip install "smartmock[faker]"
```

For Pydantic v2 models:

```bash
python -m pip install "smartmock[pydantic]"
```

When installing from the cloned repository, use:

```bash
python -m pip install ".[faker]"
```

From a cloned repository, install Pydantic support with:

```bash
python -m pip install ".[pydantic]"
```

## Quick Start

```python
from dataclasses import dataclass

from smartmock import mock


@dataclass
class User:
    id: int
    name: str
    email: str
    age: int
    is_active: bool


user = mock(User)

print(user)
```

Example output:

```text
User(
    id=71066,
    name='Alex Johnson',
    email='s46ozcj9@test.com',
    age=32,
    is_active=False
)
```

Generated values are randomized, so your output will differ.

## Batch Generation

Pass `count` to generate multiple independent instances with one `mock()`
call. A single seeded random generator is shared across the batch, so repeating
the call with the same model and seed reproduces the full list:

```python
users = mock(User, count=10, seed=42)
assert len(users) == 10
```

Batch generation also works with `TypedDict`, Pydantic v2 models, Faker,
nested models, and custom strategies. `count` must be a positive integer;
booleans are not accepted. The default `count=1` preserves the existing
behavior and returns one object; `count>1` returns a list.

## TypedDict Values

`mock()` can generate a regular `dict` from a `TypedDict` definition. Required
keys are always generated; each optional key is included with a seeded 50%
chance. `total=False`, `Required`, `NotRequired`, inherited fields, and nested
TypedDict values are supported:

```python
import sys
from typing import TypedDict

if sys.version_info >= (3, 11):
    from typing import NotRequired, Required
else:
    from typing_extensions import NotRequired, Required

from smartmock import mock


class Address(TypedDict):
    city: str


class User(TypedDict, total=False):
    id: Required[int]
    name: Required[str]
    email: NotRequired[str]
    address: NotRequired[Address]


user = mock(User, seed=42)
```

`Optional[T]` describes a value that may be `None`; it does not make the key
optional. Recursive dataclass, `TypedDict`, and Pydantic model structures share a
10-level nesting limit. The root generated object counts as a level, and
exceeding the limit raises `ValueError`, including when recursion passes
through `Optional`, `Union`, or collections. On Python 3.10, import
`Required` and `NotRequired` from
`typing_extensions` if they are unavailable in `typing`; install it separately
if needed.

## Faker Integration

Install the optional dependency and explicitly enable Faker when generating
data:

```python
user = mock(User, seed=42, use_faker=True)
```

Faker is used for generated, unconstrained string fields named `name`,
`first_name`, `last_name`, `email`, `address`, `city`, `country`, `phone`,
`company`, `job`, or `username`. Other field names and non-string fields use
smartmock's normal generation. Explicit `Field` values and length-constrained
strings keep their existing behavior. Field-specific and type-wide user
strategies take precedence for these Faker-backed fields.

Faker is not imported unless one of these fields is generated with
`use_faker=True`. Without the extra, normal imports and default generation
continue to work as before. If Faker mode reaches a supported field without
Faker installed, smartmock raises an `ImportError` with the installation
command. Installing Faker does not change default generation; opt in with
`use_faker=True`.

Faker-backed generation uses the supplied seed. Reproducibility is expected
for the same model, seed, and Faker version.

## Pydantic v2

Install the `pydantic` extra to generate Pydantic v2 `BaseModel` instances:

```python
from pydantic import BaseModel, Field

from smartmock import mock


class User(BaseModel):
    age: int = Field(ge=18, le=90)
    email: str


user = mock(User, seed=42)
```

Generated input is validated through Pydantic's public `model_validate` API.
Pydantic defaults, default factories, nested models, supported aliases,
numeric and length constraints, and a safe subset of regex patterns are
handled. Unsupported constraint metadata or regex constructs raise an error
instead of being silently ignored. Pydantic v1 is not supported. Regular
dataclass and `TypedDict` generation does not require or import Pydantic.
Pydantic annotations must also be supported by Pydantic's own schema
generation; for example, Pydantic v2 does not support `bytearray` by default.

## Reproducible Data

Use `seed` to generate the same data across runs:

```python
user1 = mock(User, seed=42)
user2 = mock(User, seed=42)

assert user1 == user2
```

The same seed and model produce the same generated values, provided the model and generation logic remain unchanged.

## Field Configuration

Use `Field` to customize generated values:

```python
from dataclasses import dataclass

from smartmock import Field, mock


@dataclass
class Product:
    name: str
    price: float = Field(min=10, max=500)
    quantity: int = Field(min=1, max=100)
    tags: list[str] = Field(min_length=2, max_length=5)


product = mock(Product, seed=42)
```

### Available Field Options

| Option | Description |
| --- | --- |
| `min` | Minimum numeric value |
| `max` | Maximum numeric value |
| `min_length` | Minimum string or collection length |
| `max_length` | Maximum string or collection length |
| `choices` | Select a value from the provided options |
| `default` | Use a specified default value |
| `factory` | Generate a value using a callable |

Only one of `choices`, `default`, or `factory` can be specified.

`min` and `max` apply only to `int` and `float` values; numeric bounds must be
finite. One-sided bounds are supported. Fractional bounds for integer fields
are rounded inward (`ceil(min)` and `floor(max)`); if no integer satisfies the
range, generation raises `ValueError`. Length constraints apply to strings and
supported collections, including `bytes` and `bytearray`. Pydantic's
`ge`/`gt`/`le`/`lt`, `multiple_of`, and decimal precision constraints are
handled through its own `Field` metadata. For sets and dictionaries with known finite element or
key types (`bool`, `Literal`, or `Enum`), the generated size is capped by that
cardinality; an impossible explicit `min_length` raises `ValueError`.

## Annotated Types

You can also configure fields using `typing.Annotated`:

```python
from dataclasses import dataclass
from typing import Annotated

from smartmock import Field, mock


@dataclass
class User:
    age: Annotated[int, Field(min=18, max=90)]
    username: Annotated[str, Field(min_length=5, max_length=12)]


user = mock(User, seed=42)
```

Explicit dataclass field configuration takes precedence over `Annotated` configuration.

## Date and Time Types

`date`, `datetime`, and `time` fields are generated through the built-in
strategies and respect the provided seed:

```python
from dataclasses import dataclass
from datetime import date, datetime, time

from smartmock import mock


@dataclass
class Appointment:
    created_at: datetime
    event_date: date
    starts_at: time


appointment = mock(Appointment, seed=42)
```

The built-in `date` and `datetime` strategies generate dates from
`2000-01-01` through `2027-05-19`, inclusive. Datetimes have one-second
precision and include the full final day. The built-in `time` strategy covers
`00:00:00` through `23:59:59.999999`.

Built-in strategies return naive `datetime` and `time` values. Values supplied
through `Field(default=...)`, `Field(factory=...)`, `Field(choices=...)`, or a
custom strategy may be timezone-aware.

## Decimal Values

Use `decimal.Decimal` for exact decimal values:

```python
from dataclasses import dataclass
from decimal import Decimal

from smartmock import Field, mock


@dataclass
class Invoice:
    amount: Decimal
    tax_rate: Decimal = Field(default=Decimal("0.0825"))


invoice = mock(Invoice, seed=42)
```

The built-in strategy generates values from `-999999` through `999999`,
including zero, with up to four decimal places. It constructs values from
decimal strings, not binary floating-point numbers.

## Union and Literal Types

Union annotations generate a value from one of their supported member types.
Optional annotations may also generate `None`. `Literal` annotations generate
one of their declared values:

```python
from dataclasses import dataclass
from typing import Literal, Optional, Union

from smartmock import mock


@dataclass
class Event:
    value: Union[int, str]
    retry_count: Optional[int]
    status: Literal["queued", "sent"]


event = mock(Event, seed=42)
```

The same annotations can use the `|` syntax on Python 3.10 and newer, for
example `int | str` and `int | None`.

## Custom Strategies

Subclass `Strategy` and register it with `StrategyResolver`. A strategy can be
registered for every field of a type or for one field name and type:

```python
from dataclasses import dataclass

from smartmock import StrategyResolver, mock
from smartmock.strategies import Strategy


class PhoneStrategy(Strategy):
    def generate(self, rng=None) -> str:
        return "+1-555-0100"


@dataclass
class Contact:
    phone: str


StrategyResolver.register(
    str,
    PhoneStrategy,
    field_name="phone",
)

try:
    contact = mock(Contact, seed=42)
finally:
    StrategyResolver.unregister(str, field_name="phone")
```

Field-specific custom strategies take precedence over built-in field strategies.
Built-in field strategies take precedence over type-wide custom strategies,
which take precedence over built-in type strategies.

Type-wide and field-specific custom strategies also override built-in
generation for `Enum` subclasses and `uuid.UUID`. `Field(default=...)`,
`Field(factory=...)`, and `Field(choices=...)` are applied before strategy
resolution.

## Nested Dataclasses

Nested dataclasses are generated automatically:

```python
from dataclasses import dataclass

from smartmock import mock


@dataclass
class Address:
    city: str
    zip_code: int


@dataclass
class User:
    name: str
    address: Address


user = mock(User, seed=42)
```

## Supported Types

| Type | Support |
| --- | --- |
| `int` | Yes |
| `float` | Yes |
| `decimal.Decimal` | Yes |
| `str` | Yes |
| `bool` | Yes |
| `bytes` | Yes |
| `bytearray` | Yes |
| `Any` | Yes; selects a generated scalar value |
| `datetime.date` | Yes |
| `datetime.datetime` | Yes |
| `datetime.time` | Yes |
| `uuid.UUID` | Yes |
| `Enum` | Yes |
| `Literal[...]` | Yes |
| Nested dataclasses | Yes |
| `list[T]` | Yes |
| `dict[K, V]` | Yes |
| `set[T]` | Yes |
| `frozenset[T]` | Yes |
| `tuple[T, ...]` | Yes |
| `tuple[T1, T2, ...]` | Yes |
| `Union[T1, T2, ...]` / `T1 | T2` | Yes |
| `Optional[T]` / `T | None` | Yes |
| `Annotated[T, ...]` | Yes |
| `None` | Yes |
| `TypedDict` | Yes; returns a regular `dict` |
| Pydantic v2 `BaseModel` | Yes; install the `pydantic` extra |

Unsupported or unresolved types raise errors rather than being silently converted.

## Limitations

- `mock()` accepts dataclass and `TypedDict` classes, and Pydantic v2
  `BaseModel` classes when Pydantic v2 is installed.
- Collection types must specify their element types.
- Dictionary keys and set elements must be hashable.
- Sets and dictionaries require unique generated values or keys; if a finite
  cardinality is known, it limits their maximum generated size.
- Recursive dataclass, `TypedDict`, and Pydantic model generation stops at 10
  nested object levels, counting the root.
- Fixed-length tuples follow their type annotations.
- `init=False` dataclass fields are left to the dataclass implementation and its `__post_init__` method.
- Not every type from the Python typing system is supported.

## Development

The `tests/` directory is for maintainers and CI; it is not included in the
installed wheel or source distribution.

Run the test suite:

```bash
python -m pytest -v
```

Build the distribution:

```bash
python -m build
```

Check the distribution:

```bash
python -m twine check dist/*
```

## License

This project is licensed under the MIT License.
