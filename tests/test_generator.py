from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

import pytest

from smartmock import Field, mock


# ==========================================
# Test models
# ==========================================

class Role(Enum):
    ADMIN = "admin"
    USER = "user"


@dataclass
class Address:
    city: str
    street: str


@dataclass
class User:
    id: int
    name: str
    email: str
    age: int | None
    is_active: bool
    tags: list[str]
    scores: dict[str, int]
    coordinates: tuple[float, float]
    unique_id: UUID
    role: Role
    address: Address


@dataclass
class ConfiguredUser:
    age: int = Field(min=18, max=65)
    balance: float = Field(min=100, max=5000)
    username: str = Field(min_length=5, max_length=12)
    tags: list[str] = Field(min_length=2, max_length=5)


@dataclass
class AnnotatedModel:
    age: Annotated[int, Field(min=21, max=30)]
    username: Annotated[str, Field(min_length=8, max_length=8)]
    scores: list[Annotated[int, Field(min=50, max=50)]]
    optional_age: Annotated[int, Field(min=40, max=40)] | None


@dataclass
class AnnotatedOverrideModel:
    age: Annotated[int, Field(min=10, max=20)] = Field(
        min=40,
        max=40,
    )


@dataclass
class CustomUser:
    role: str = Field(choices=["admin", "user", "guest"])
    country: str = Field(default="Germany")
    token: str = Field(factory=lambda: "custom-token")
    settings: dict = Field(
        default={"theme": "dark"}
    )


@dataclass
class ImpossibleSetModel:
    values: set[bool] = Field(
        min_length=3,
        max_length=3,
    )


@dataclass
class ImpossibleDictModel:
    values: dict[bool, str] = Field(
        min_length=3,
        max_length=3,
    )


@dataclass
class UnhashableSetModel:
    values: set[list[int]]


@dataclass
class UnhashableDictModel:
    values: dict[list[int], str]


# ==========================================
# Forward reference models
# ==========================================

@dataclass
class ForwardReferenceModel:
    address: LaterAddress
    addresses: list[LaterAddress]


@dataclass
class LaterAddress:
    city: str
    street: str


# ==========================================
# Basic generation tests
# ==========================================

def test_mock_creates_dataclass():
    user = mock(User)

    assert isinstance(user, User)


def test_mock_generates_correct_types():
    user = mock(User, seed=42)

    assert isinstance(user.id, int)
    assert isinstance(user.name, str)
    assert isinstance(user.email, str)
    assert user.age is None or isinstance(user.age, int)
    assert isinstance(user.is_active, bool)
    assert isinstance(user.tags, list)
    assert isinstance(user.scores, dict)
    assert isinstance(user.coordinates, tuple)
    assert isinstance(user.unique_id, UUID)
    assert isinstance(user.role, Role)
    assert isinstance(user.address, Address)


def test_mock_generates_smart_fields():
    user = mock(User, seed=42)

    assert user.name
    assert "@" in user.email
    assert user.age is None or 18 <= user.age <= 100
    assert isinstance(user.id, int)


def test_mock_rejects_non_dataclass():
    class RegularClass:
        pass

    with pytest.raises(TypeError):
        mock(RegularClass)


# ==========================================
# Seed tests
# ==========================================

def test_same_seed_produces_same_data():
    user1 = mock(User, seed=42)
    user2 = mock(User, seed=42)

    assert user1 == user2


def test_seeded_calls_are_independent_of_other_calls():
    expected = mock(User, seed=42)
    mock(User)
    mock(User, seed=123)
    actual = mock(User, seed=42)

    assert actual == expected


def test_different_seeds_produce_different_data():
    user1 = mock(User, seed=42)
    user2 = mock(User, seed=123)

    assert user1 != user2


def test_seed_works_with_nested_dataclasses():
    user1 = mock(User, seed=42)
    user2 = mock(User, seed=42)

    assert user1.address == user2.address


def test_seed_works_with_uuid():
    user1 = mock(User, seed=42)
    user2 = mock(User, seed=42)

    assert user1.unique_id == user2.unique_id


def test_seed_works_with_collections():
    user1 = mock(User, seed=42)
    user2 = mock(User, seed=42)

    assert user1.tags == user2.tags
    assert user1.scores == user2.scores


# ==========================================
# Field constraints tests
# ==========================================

def test_field_numeric_constraints():
    user = mock(ConfiguredUser, seed=42)

    assert 18 <= user.age <= 65
    assert 100 <= user.balance <= 5000


def test_field_string_length_constraints():
    user = mock(ConfiguredUser, seed=42)

    assert 5 <= len(user.username) <= 12


def test_field_collection_length_constraints():
    user = mock(ConfiguredUser, seed=42)

    assert 2 <= len(user.tags) <= 5


def test_field_seed_reproducibility():
    user1 = mock(ConfiguredUser, seed=42)
    user2 = mock(ConfiguredUser, seed=42)

    assert user1 == user2


def test_field_rejects_invalid_range():
    with pytest.raises(ValueError):
        Field(min=100, max=10)


def test_field_rejects_invalid_length():
    with pytest.raises(ValueError):
        Field(min_length=10, max_length=5)


# ==========================================
# Field custom values tests
# ==========================================

def test_field_choices():
    user = mock(CustomUser, seed=42)

    assert user.role in ["admin", "user", "guest"]


def test_field_choices_reproducibility():
    user1 = mock(CustomUser, seed=42)
    user2 = mock(CustomUser, seed=42)

    assert user1.role == user2.role


def test_field_default():
    user = mock(CustomUser, seed=42)

    assert user.country == "Germany"


def test_field_factory():
    user = mock(CustomUser, seed=42)

    assert user.token == "custom-token"


def test_field_default_uses_independent_mutable_values():
    user1 = mock(CustomUser, seed=42)
    user2 = mock(CustomUser, seed=42)

    user1.settings["theme"] = "light"

    assert user2.settings["theme"] == "dark"
    assert user1.settings is not user2.settings


def test_field_rejects_empty_choices():
    with pytest.raises(ValueError):
        Field(choices=[])


def test_field_rejects_multiple_custom_options():
    with pytest.raises(ValueError):
        Field(
            default="test",
            choices=["test", "other"],
        )


def test_field_rejects_non_callable_factory():
    with pytest.raises(TypeError):
        Field(factory="not a function")


# ==========================================
# Safe set and dict generation tests
# ==========================================

def test_set_generates_exact_requested_length():
    @dataclass
    class Model:
        values: set[str] = Field(
            min_length=5,
            max_length=5,
        )

    result = mock(Model, seed=42)

    assert len(result.values) == 5


def test_dict_generates_exact_requested_length():
    @dataclass
    class Model:
        values: dict[str, int] = Field(
            min_length=5,
            max_length=5,
        )

    result = mock(Model, seed=42)

    assert len(result.values) == 5


def test_set_raises_when_unique_values_are_impossible():
    with pytest.raises(
        ValueError,
        match="unique elements",
    ):
        mock(ImpossibleSetModel, seed=42)


def test_dict_raises_when_unique_keys_are_impossible():
    with pytest.raises(
        ValueError,
        match="unique keys",
    ):
        mock(ImpossibleDictModel, seed=42)


def test_set_rejects_unhashable_elements():
    with pytest.raises(
        TypeError,
        match="must be hashable",
    ):
        mock(UnhashableSetModel, seed=42)


def test_dict_rejects_unhashable_keys():
    with pytest.raises(
        TypeError,
        match="must be hashable",
    ):
        mock(UnhashableDictModel, seed=42)


# ==========================================
# Postponed annotations tests
# ==========================================

def test_future_annotations_are_resolved():
    user = mock(User, seed=42)

    assert isinstance(user.name, str)
    assert isinstance(user.id, int)
    assert isinstance(user.tags, list)
    assert isinstance(user.address, Address)


def test_forward_references_are_resolved():
    result = mock(ForwardReferenceModel, seed=42)

    assert isinstance(result.address, LaterAddress)
    assert isinstance(result.address.city, str)
    assert isinstance(result.address.street, str)


def test_forward_references_inside_collections():
    result = mock(ForwardReferenceModel, seed=42)

    assert isinstance(result.addresses, list)
    assert len(result.addresses) >= 1
    assert all(
        isinstance(address, LaterAddress)
        for address in result.addresses
    )


def test_forward_reference_seed_reproducibility():
    result1 = mock(ForwardReferenceModel, seed=42)
    result2 = mock(ForwardReferenceModel, seed=42)

    assert result1 == result2


# ==========================================
# Annotated tests
# ==========================================

def test_annotated_numeric_constraints():
    result = mock(AnnotatedModel, seed=42)

    assert 21 <= result.age <= 30
    assert result.optional_age is None or result.optional_age == 40


def test_annotated_string_length_constraints():
    result = mock(AnnotatedModel, seed=42)

    assert len(result.username) == 8


def test_annotated_constraints_inside_collections():
    result = mock(AnnotatedModel, seed=42)

    assert result.scores
    assert all(value == 50 for value in result.scores)


def test_dataclass_field_config_overrides_annotated_config():
    result = mock(AnnotatedOverrideModel, seed=42)

    assert result.age == 40


def test_annotated_generation_is_seed_reproducible():
    result1 = mock(AnnotatedModel, seed=123)
    result2 = mock(AnnotatedModel, seed=123)

    assert result1 == result2


def test_init_false_field_is_not_passed_to_constructor():
    from dataclasses import field

    @dataclass
    class Model:
        name: str
        internal_id: int = field(init=False, default=100)

    result = mock(Model, seed=42)

    assert isinstance(result.name, str)
    assert result.internal_id == 100


from typing import Optional, Union


def test_union_with_multiple_types():
    @dataclass
    class Model:
        value: int | str

    result = mock(Model, seed=42)

    assert isinstance(result.value, (int, str))


def test_union_with_three_types():
    @dataclass
    class Model:
        value: int | str | bool

    result = mock(Model, seed=42)

    assert type(result.value) in (int, str, bool)


def test_typing_union_is_supported():
    @dataclass
    class Model:
        value: Union[int, str, float]

    result = mock(Model, seed=42)

    assert type(result.value) in (int, str, float)


def test_optional_union_with_multiple_types():
    @dataclass
    class Model:
        value: int | str | None

    result = mock(Model, seed=42)

    assert result.value is None or type(result.value) in (int, str)


def test_union_inside_list():
    @dataclass
    class Model:
        values: list[int | str]

    result = mock(Model, seed=42)

    assert result.values
    assert all(
        type(value) in (int, str)
        for value in result.values
    )


def test_union_seed_reproducibility():
    @dataclass
    class Model:
        value: int | str | float

    result1 = mock(Model, seed=42)
    result2 = mock(Model, seed=42)

    assert result1 == result2


def test_optional_union_preserves_none_probability():
    @dataclass
    class Model:
        value: int | str | None

    none_count = sum(
        mock(Model, seed=seed).value is None
        for seed in range(1000)
    )

    assert 100 <= none_count <= 300


@pytest.mark.parametrize(
    "invalid_seed",
    [
        True,
        False,
        3.14,
        "42",
        [],
        {},
    ],
)
def test_mock_rejects_invalid_seed(invalid_seed):
    @dataclass
    class Model:
        value: int

    with pytest.raises(
        TypeError,
        match="seed must be an integer or None",
    ):
        mock(Model, seed=invalid_seed)


def test_mock_accepts_none_seed():
    @dataclass
    class Model:
        value: int

    result = mock(Model, seed=None)

    assert isinstance(result.value, int)


def test_mock_accepts_integer_seed():
    @dataclass
    class Model:
        value: int

    result = mock(Model, seed=42)

    assert isinstance(result.value, int)


def test_field_rejects_numeric_constraints_for_string():
    @dataclass
    class Model:
        name: str = Field(min=10)

    with pytest.raises(TypeError, match="min/max constraints"):
        mock(Model)


def test_field_rejects_length_constraints_for_integer():
    @dataclass
    class Model:
        age: int = Field(min_length=2)

    with pytest.raises(TypeError, match="min_length/max_length"):
        mock(Model)


def test_field_accepts_numeric_constraints_for_integer():
    @dataclass
    class Model:
        age: int = Field(min=18, max=90)

    result = mock(Model, seed=42)

    assert 18 <= result.age <= 90


def test_field_accepts_length_constraints_for_string():
    @dataclass
    class Model:
        name: str = Field(min_length=3, max_length=10)

    result = mock(Model, seed=42)

    assert 3 <= len(result.name) <= 10


def test_field_accepts_length_constraints_for_list():
    @dataclass
    class Model:
        values: list[int] = Field(min_length=2, max_length=5)

    result = mock(Model, seed=42)

    assert 2 <= len(result.values) <= 5


def test_field_rejects_numeric_constraints_for_union_with_string():
    @dataclass
    class Model:
        value: int | str = Field(min=10)

    with pytest.raises(TypeError, match="min/max constraints"):
        mock(Model)


def test_field_rejects_constraints_even_with_default():
    @dataclass
    class Model:
        name: str = Field(min=10, default="Alex")

    with pytest.raises(TypeError, match="min/max constraints"):
        mock(Model)


def test_bytes_generation_is_seed_reproducible():
    @dataclass
    class Model:
        value: bytes

    result1 = mock(Model, seed=42)
    result2 = mock(Model, seed=42)

    assert isinstance(result1.value, bytes)
    assert len(result1.value) == 10
    assert result1 == result2


def test_explicit_none_generation():
    @dataclass
    class Model:
        value: None

    result = mock(Model, seed=42)

    assert result.value is None


def test_literal_generation_returns_an_allowed_value():
    @dataclass
    class Model:
        value: Literal["ready", 42, False]

    result = mock(Model, seed=42)
    repeated_result = mock(Model, seed=42)

    assert result.value in ("ready", 42, False)
    assert type(result.value) in (str, int, bool)
    assert result == repeated_result


def test_heterogeneous_tuple_generation():
    @dataclass
    class Model:
        value: tuple[int, str, bool]

    result = mock(Model, seed=42)

    assert type(result.value[0]) is int
    assert isinstance(result.value[1], str)
    assert isinstance(result.value[2], bool)


def test_typing_optional_generates_none_or_inner_type():
    @dataclass
    class Model:
        value: Optional[int]

    values = [
        mock(Model, seed=seed).value
        for seed in range(100)
    ]

    assert any(value is None for value in values)
    assert any(type(value) is int for value in values)
    assert all(value is None or type(value) is int for value in values)


def test_nested_union_generates_a_member_type():
    @dataclass
    class Model:
        value: Union[int, Union[str, float]]

    values = [
        mock(Model, seed=seed).value
        for seed in range(100)
    ]

    assert all(type(value) in (int, str, float) for value in values)


def test_annotated_optional_and_field_override():
    @dataclass
    class Model:
        annotated_value: Annotated[
            Optional[int],
            Field(min=10, max=10),
        ]
        overridden_value: Annotated[
            Optional[int],
            Field(min=10, max=10),
        ] = Field(min=40, max=40)

    results = [
        mock(Model, seed=seed)
        for seed in range(100)
    ]

    assert all(
        result.annotated_value is None
        or result.annotated_value == 10
        for result in results
    )
    assert all(
        result.overridden_value is None
        or result.overridden_value == 40
        for result in results
    )
    assert any(result.annotated_value == 10 for result in results)
    assert any(result.overridden_value == 40 for result in results)


def test_numeric_and_length_constraints_apply_to_union_members():
    @dataclass
    class Model:
        number: Optional[Union[int, float]] = Field(
            min=7,
            max=7,
        )
        sized: Optional[Union[str, list[int]]] = Field(
            min_length=4,
            max_length=4,
        )

    results = [
        mock(Model, seed=seed)
        for seed in range(100)
    ]

    assert all(
        result.number is None
        or (
            type(result.number) in (int, float)
            and result.number == 7
        )
        for result in results
    )
    assert all(
        result.sized is None or len(result.sized) == 4
        for result in results
    )
