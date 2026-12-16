
# smartmock

**Type-aware mock data generation for Python dataclasses.**

`smartmock` automatically generates realistic mock data based on Python type annotations and field names. It is designed to simplify testing, prototyping, and database seeding.

## Features

- Automatic mock generation for Python dataclasses.
- Type-aware generation for common Python types.
- Smart field-name recognition (`name`, `email`, `age`, `id`).
- Reproducible results with a random seed.
- Support for nested dataclasses.
- Support for collections: `list`, `dict`, `set`, and `tuple`.
- Support for `UUID` and `Enum`.
- Field constraints using `Field`.
- Field constraints using `typing.Annotated`.
- No runtime dependencies.

## Requirements

- Python 3.10+
- No third-party runtime dependencies.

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
| `str` | Yes |
| `bool` | Yes |
| `datetime.date` | Yes |
| `datetime.datetime` | Yes |
| `uuid.UUID` | Yes |
| `Enum` | Yes |
| Nested dataclasses | Yes |
| `list[T]` | Yes |
| `dict[K, V]` | Yes |
| `set[T]` | Yes |
| `tuple[T, ...]` | Yes |
| `Optional[T]` / `T | None` | Yes |
| `Annotated[T, ...]` | Yes |

Unsupported or unresolved types raise errors rather than being silently converted.

## Limitations

- Only dataclass classes are accepted by `mock()`.
- Collection types must specify their element types.
- Dictionary keys and set elements must be hashable.
- Sets and dictionaries require unique generated values or keys.
- Fixed-length tuples follow their type annotations.
- `init=False` dataclass fields are left to the dataclass implementation and its `__post_init__` method.
- Not every type from the Python typing system is supported.

## Development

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
