# smartmock

**Automatic, type-aware test data generation for Python models.**

`smartmock` generates ready-to-use test objects from Python type annotations, field names, and constraints.

Instead of manually creating test data, define your model once and let `smartmock` generate valid instances.

Supports:

- Python dataclasses
- `TypedDict`
- Pydantic v2 models
- Nested models and collections
- Field constraints and `Annotated`
- Custom generation strategies
- Reproducible and batch generation
- Optional Faker integration

**Python 3.10+ · MIT License · No required runtime dependencies**

---

## Installation

Install from PyPI:

```bash
pip install smartmock
```

Optional integrations:

```bash
# Realistic names, emails, addresses, etc.
pip install "smartmock[faker]"

# Pydantic v2 support
pip install "smartmock[pydantic]"

# All optional integrations
pip install "smartmock[faker,pydantic]"
```

Faker and Pydantic are optional. Neither is required for regular dataclass or `TypedDict` generation.

## Quick Start

Define a dataclass and call `mock()`:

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

Values are randomized, so your output will differ.

That's it. No factories, fixtures, or manually constructed objects required.

## Core Features

### 1. Type-aware generation

`smartmock` uses type annotations to determine which values to generate.

```python
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from smartmock import mock


@dataclass
class Product:
    id: UUID
    name: str
    price: Decimal
    available: bool
    created_at: datetime
    release_date: date
    description: Optional[str]


product = mock(Product)
```

Supported types include:

- `int`, `float`, `str`, `bool`
- `bytes`, `bytearray`
- `decimal.Decimal`
- `datetime.date`, `datetime.datetime`, `datetime.time`
- `uuid.UUID`
- `Enum`
- `Any`, `None`
- `Literal`
- `Union` and `Optional`
- `Annotated`
- Collections: `list`, `dict`, `set`, `frozenset`, `tuple`

### 2. Field constraints

Use `Field` to control generated values.

```python
from dataclasses import dataclass

from smartmock import Field, mock


@dataclass
class User:
    age: int = Field(min=18, max=90)
    username: str = Field(min_length=5, max_length=15)
    score: float = Field(min=0, max=100)
    tags: list[str] = Field(min_length=2, max_length=5)


user = mock(User)
```

Available `Field` options:

| Option | Description |
|---|---|
| `min` | Minimum numeric value |
| `max` | Maximum numeric value |
| `min_length` | Minimum string or collection length |
| `max_length` | Maximum string or collection length |
| `choices` | Select from provided values |
| `default` | Use a specified default value |
| `factory` | Generate a value using a callable |

Only one of `choices`, `default`, or `factory` can be specified.

Numeric bounds apply to `int` and `float`. Integer bounds are rounded inward when fractional. Impossible constraints raise `ValueError` rather than silently generating invalid values.

### 3. Annotated support

Constraints can also be declared using `typing.Annotated`.

```python
from dataclasses import dataclass
from typing import Annotated

from smartmock import Field, mock


@dataclass
class User:
    age: Annotated[int, Field(min=18, max=90)]
    username: Annotated[str, Field(min_length=5, max_length=12)]


user = mock(User)
```

Explicit dataclass field configuration takes precedence over `Annotated` configuration.

### 4. Pydantic v2 support

Generate Pydantic models directly.

Install the optional integration:

```bash
pip install "smartmock[pydantic]"
```

Example:

```python
from pydantic import BaseModel, Field

from smartmock import mock


class User(BaseModel):
    name: str
    age: int = Field(ge=18, le=90)
    email: str
    balance: float = Field(ge=0, le=10000)


user = mock(User)

print(user)
```

`smartmock` supports:

- Pydantic v2 `BaseModel`
- Numeric constraints (`ge`, `gt`, `le`, `lt`)
- `multiple_of`
- String and collection length constraints
- Decimal precision constraints
- Defaults and default factories
- Nested models
- Supported aliases
- Optional and Union fields
- Safe subset of regex patterns

Generated input is validated using Pydantic's public `model_validate` API.

Unsupported constraint metadata or regex constructs raise errors instead of being silently ignored.

**Pydantic v1 is not supported.**

Regular dataclasses and `TypedDict` do not require Pydantic.

### 5. TypedDict support

Generate dictionaries from `TypedDict` definitions.

```python
from typing import TypedDict, NotRequired, Required

from smartmock import mock


class Address(TypedDict):
    city: str
    zip_code: int


class User(TypedDict, total=False):
    id: Required[int]
    name: Required[str]
    email: NotRequired[str]
    address: NotRequired[Address]


user = mock(User, seed=42)
```

Supported features:

- Required and optional keys
- `total=False`
- `Required` and `NotRequired`
- Inherited `TypedDict` definitions
- Nested `TypedDict` values

Optional keys are included with a seeded 50% chance.

`Optional[T]` means a value may be `None`; it does not make a `TypedDict` key optional.

On Python 3.10, `Required` and `NotRequired` may need to be imported from `typing_extensions`.

### 6. Nested models

Nested dataclasses, `TypedDict`, and Pydantic models are generated automatically.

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
    age: int
    address: Address


user = mock(User)
```

Recursive structures are supported with a maximum nesting depth of 10 object levels, including the root object.

Exceeding the limit raises `ValueError`.

### 7. Batch generation

Generate multiple independent instances with one call:

```python
users = mock(User, count=100, seed=42)

assert len(users) == 100
```

Batch generation supports dataclasses, `TypedDict`, Pydantic models, nested models, Faker, and custom strategies.

- `count=1` returns a single object.
- `count>1` returns a list.
- `count` must be a positive integer.
- A single seeded random generator is shared across the batch.

### 8. Reproducible generation

Use `seed` to reproduce generated values:

```python
user1 = mock(User, seed=42)
user2 = mock(User, seed=42)

assert user1 == user2
```

The same model and seed produce the same values as long as the model and generation logic remain unchanged.

For Faker-backed generation, reproducibility also depends on the Faker version.

### 9. Faker integration

`smartmock` can optionally use Faker to generate realistic personal and contact information.

Install:

```bash
pip install "smartmock[faker]"
```

Enable it explicitly:

```python
user = mock(User, seed=42, use_faker=True)
```

Faker-backed string generation recognizes these field names:

- `name`
- `first_name`
- `last_name`
- `email`
- `address`
- `city`
- `country`
- `phone`
- `company`
- `job`
- `username`

Other fields use normal `smartmock` generation.

Faker is loaded lazily and is not required for default generation. Installing Faker does not enable it automatically.

### 10. Custom strategies

You can extend generation with your own strategies.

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

Strategies can be registered:

- For a specific field and type.
- For every field of a particular type.

Field-specific strategies take precedence over built-in field strategies. Built-in field strategies take precedence over type-wide custom strategies, which take precedence over built-in type strategies.

Explicit `Field(default=...)`, `Field(factory=...)`, and `Field(choices=...)` values are applied before strategy resolution.

---

## Using smartmock with pytest

`smartmock` works with ordinary pytest tests.

```python
from smartmock import mock


def test_user_registration():
    user = mock(User, seed=42)

    assert user.age >= 18
    assert user.email
```

For multiple test inputs:

```python
def test_users():
    users = mock(User, count=20, seed=42)

    assert len(users) == 20

    for user in users:
        assert user.email
```

No special pytest plugin is required.

## Limitations

A few implementation details are worth knowing:

- `mock()` accepts dataclass and `TypedDict` classes, and Pydantic v2 `BaseModel` classes when Pydantic v2 is installed.
- Collection types must specify their element types.
- Dictionary keys and set elements must be hashable.
- Sets and dictionaries require unique generated values or keys.
- Finite collection cardinality limits generated collection sizes where applicable.
- Recursive model generation has a maximum depth of 10 object levels.
- Fixed-length tuples follow their type annotations.
- Dataclass fields with `init=False` are left to the dataclass implementation and its `__post_init__` method.
- Not every construct from Python's typing system is supported.
- Unsupported or unresolved types raise errors rather than being silently converted.

## Development

Clone the repository:

```bash
git clone https://github.com/notrip-afk/smartmock.git
cd smartmock
```

Install development dependencies:

```bash
python -m pip install -e ".[dev,faker,pydantic]"
```

Run tests:

```bash
python -m pytest -v
```

Run quality checks:

```bash
python -m ruff check smartmock tests
python -m ruff format --check smartmock tests
python -m pyright
```

Build distributions:

```bash
python -m build
```

Validate distributions:

```bash
python -m twine check dist/*
```

The `tests/` directory is used for development and CI and is not included in the installed distribution.

## License

MIT License.

---

**smartmock** — less boilerplate, more testing.