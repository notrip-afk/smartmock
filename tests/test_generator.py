from __future__ import annotations

import math
import random
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Annotated, Any, Literal, Optional, Union
from uuid import UUID

import pytest

from smartmock import Field, StrategyResolver, mock
from smartmock.generator import _finite_cardinality, generate_value

# ==========================================
# Test models
# ==========================================


class Role(Enum):
    ADMIN = "admin"
    USER = "user"


@dataclass
class RecursiveDataclass:
    child: RecursiveDataclass


@dataclass
class OptionalRecursiveDataclass:
    child: OptionalRecursiveDataclass | None


@dataclass
class DeepLeaf:
    value: int


@dataclass
class DeepBranch:
    leaf: DeepLeaf


@dataclass
class DeepRoot:
    branch: DeepBranch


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
    settings: dict = Field(default={"theme": "dark"})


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


def test_recursive_dataclass_raises_clear_depth_error():
    with pytest.raises(
        ValueError,
        match="Maximum dataclass nesting depth",
    ):
        mock(RecursiveDataclass, seed=42)


def test_optional_recursive_dataclass_obeys_depth_limit():
    class AlwaysRecurseRng:
        def random(self):
            return 0.99

        def choice(self, sequence):
            return sequence[0]

    with pytest.raises(
        ValueError,
        match="Maximum dataclass nesting depth",
    ):
        mock(OptionalRecursiveDataclass, _rng=AlwaysRecurseRng())


def test_multiple_levels_of_regular_dataclasses_still_generate():
    result = mock(DeepRoot, seed=42)

    assert isinstance(result.branch, DeepBranch)
    assert isinstance(result.branch.leaf, DeepLeaf)
    assert isinstance(result.branch.leaf.value, int)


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


def test_integer_minimum_above_default_range_is_supported():
    @dataclass
    class Model:
        value: int = Field(min=101)

    values = [mock(Model, seed=seed).value for seed in range(10)]

    assert all(101 <= value <= 183 for value in values)


def test_integer_maximum_below_default_range_is_supported():
    @dataclass
    class Model:
        value: int = Field(max=17)

    values = [mock(Model, seed=seed).value for seed in range(10)]

    assert all(-65 <= value <= 17 for value in values)


def test_integer_constraints_preserve_large_and_negative_bounds():
    large_bound = 10**100

    @dataclass
    class Model:
        value: int = Field(
            min=-large_bound,
            max=-large_bound + 100,
        )

    value = mock(Model, seed=42).value

    assert -large_bound <= value <= -large_bound + 100


def test_fractional_integer_bounds_round_to_valid_integer_values():
    @dataclass
    class Model:
        value: int = Field(min=0.2, max=1.9)

    results = [mock(Model, seed=seed).value for seed in range(10)]

    assert results == [1] * 10


def test_fractional_integer_bounds_without_integer_values_raise():
    @dataclass
    class Model:
        value: int = Field(min=1.1, max=1.9)

    with pytest.raises(ValueError, match="min cannot be greater than max"):
        mock(Model, seed=42)


@pytest.mark.parametrize(
    ("minimum", "maximum", "lower", "upper"),
    [
        (None, 0.5, -998.5, 0.5),
        (100.5, None, 100.5, 1000.0),
        (-100.5, None, -100.5, 1000.0),
        (None, -100.5, -1099.5, -100.5),
    ],
)
def test_float_one_sided_constraints_stay_within_bounds(
    minimum,
    maximum,
    lower,
    upper,
):
    @dataclass
    class Model:
        value: float = Field(min=minimum, max=maximum)

    values = [mock(Model, seed=seed).value for seed in range(10)]

    assert all(lower <= value <= upper for value in values)


def test_float_generation_handles_large_finite_ranges():
    @dataclass
    class Model:
        value: float = Field(min=-1e308, max=1e308)

    values = [mock(Model, seed=seed).value for seed in range(10)]

    assert all(math.isfinite(value) and -1e308 <= value <= 1e308 for value in values)


def test_float_bounds_round_inward_around_large_integers():
    minimum = 2**53 + 1
    maximum = minimum + 2

    @dataclass
    class Model:
        value: float = Field(min=minimum, max=maximum)

    values = [mock(Model, seed=seed).value for seed in range(10)]

    assert all(minimum <= value <= maximum for value in values)


def test_float_subnormal_bounds_are_respected():
    minimum = math.nextafter(0.0, 1.0)
    maximum = math.nextafter(minimum, 1.0)

    @dataclass
    class Model:
        value: float = Field(min=minimum, max=maximum)

    values = [mock(Model, seed=seed).value for seed in range(10)]

    assert all(minimum <= value <= maximum for value in values)


def test_equal_numeric_bounds_generate_the_exact_bound():
    large_integer = 10**300
    largest_float = sys.float_info.max

    @dataclass
    class Model:
        integer: int = Field(min=large_integer, max=large_integer)
        floating: float = Field(min=0.1, max=0.1)
        largest: float = Field(
            min=largest_float,
            max=largest_float,
        )

    result = mock(Model, seed=42)

    assert result.integer == large_integer
    assert result.floating == 0.1
    assert result.largest == largest_float


def test_float_constraints_at_finite_representable_limits():
    largest_float = sys.float_info.max

    @dataclass
    class Model:
        value: float = Field(
            min=-largest_float,
            max=largest_float,
        )

    values = [mock(Model, seed=seed).value for seed in range(10)]

    assert all(
        math.isfinite(value) and -largest_float <= value <= largest_float for value in values
    )


def test_float_bounds_beyond_representable_range_are_directional():
    huge_bound = 10**400

    @dataclass
    class UpperBoundModel:
        value: float = Field(max=huge_bound)

    @dataclass
    class LowerBoundModel:
        value: float = Field(min=-huge_bound)

    upper_value = mock(UpperBoundModel, seed=42).value
    lower_value = mock(LowerBoundModel, seed=42).value

    assert math.isfinite(upper_value) and upper_value <= huge_bound
    assert math.isfinite(lower_value) and lower_value >= -huge_bound


def test_float_bounds_without_representable_values_raise_value_error():
    huge_bound = 10**400

    @dataclass
    class ImpossibleLowerBound:
        value: float = Field(min=huge_bound)

    @dataclass
    class ImpossibleUpperBound:
        value: float = Field(max=-huge_bound)

    with pytest.raises(ValueError, match="finite and representable"):
        mock(ImpossibleLowerBound, seed=42)

    with pytest.raises(ValueError, match="finite and representable"):
        mock(ImpossibleUpperBound, seed=42)


def test_constrained_values_are_reproducible_with_the_same_seed():
    @dataclass
    class Model:
        integer: int = Field(min=101)
        floating: float = Field(max=0.5)

    first = mock(Model, seed=42)
    repeated = mock(Model, seed=42)

    assert first == repeated
    assert first.integer >= 101
    assert first.floating <= 0.5


@pytest.mark.parametrize(
    ("bound_name", "bound"),
    [
        ("min", float("nan")),
        ("min", float("inf")),
        ("min", float("-inf")),
        ("max", float("nan")),
        ("max", float("inf")),
        ("max", float("-inf")),
    ],
)
def test_field_rejects_non_finite_numeric_bounds(bound_name, bound):
    with pytest.raises(ValueError, match=f"{bound_name} must be finite"):
        Field(**{bound_name: bound})


def test_annotated_and_field_constraints_merge_per_explicit_value():
    @dataclass
    class Model:
        only_min: Annotated[int, Field(min=10, max=20)] = Field(min=15)
        only_max: Annotated[int, Field(min=10, max=20)] = Field(max=16)
        both: Annotated[int, Field(min=10, max=20)] = Field(
            min=12,
            max=18,
        )
        full_override: Annotated[
            int,
            Field(min=10, max=20),
        ] = Field(min=30, max=40)
        empty_override: Annotated[
            int,
            Field(min=10, max=20),
        ] = Field()

    first = mock(Model, seed=42)
    repeated = mock(Model, seed=42)

    assert first == repeated
    assert 15 <= first.only_min <= 20
    assert 10 <= first.only_max <= 16
    assert 12 <= first.both <= 18
    assert 30 <= first.full_override <= 40
    assert 10 <= first.empty_override <= 20


def test_multiple_annotated_field_metadata_preserve_unset_constraints():
    @dataclass
    class Model:
        value: Annotated[
            int,
            Field(min=10, max=20),
            Field(min=15),
        ]

    result = mock(Model, seed=42)

    assert 15 <= result.value <= 20


def test_annotated_and_field_constraints_reject_merged_conflicts():
    @dataclass
    class Model:
        value: Annotated[int, Field(min=10, max=20)] = Field(min=30)

    with pytest.raises(ValueError, match="min cannot be greater than max"):
        mock(Model, seed=42)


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


def test_mutable_field_choice_is_copied_between_calls():
    choice = {"nested": [[7]], "groups": {"first": {"tags": {"base"}}}}

    @dataclass
    class Model:
        value: object = Field(choices=[choice])

    first = mock(Model, seed=42)
    second = mock(Model, seed=42)

    assert first.value == second.value == choice
    assert first.value is not second.value
    assert first.value["nested"] is not second.value["nested"]
    assert first.value["nested"][0] is not second.value["nested"][0]
    assert first.value["groups"] is not second.value["groups"]
    assert first.value["groups"]["first"]["tags"] is not second.value["groups"]["first"]["tags"]

    first.value["nested"][0].append(8)
    first.value["groups"]["first"]["tags"].add("changed")

    assert second.value == choice


def test_mutable_field_choices_are_independent_in_batch_and_seeded():
    choices = [
        {"index": 0, "nested": [[0]]},
        {"index": 1, "nested": [[1]]},
        {"index": 2, "nested": [[2]]},
    ]

    @dataclass
    class Model:
        value: object = Field(choices=choices)

    results = mock(Model, count=6, seed=42)
    repeated = mock(Model, count=6, seed=42)

    assert [item.value for item in results] == [item.value for item in repeated]
    assert len({id(item.value) for item in results}) == len(results)
    assert len({id(item.value["nested"]) for item in results}) == len(results)
    assert len({id(item.value["nested"][0]) for item in results}) == len(results)
    assert len({id(item.value) for item in repeated}) == len(repeated)

    results[0].value["nested"][0].append(99)
    results[0].value["added"] = True

    assert "added" not in results[1].value
    assert results[1].value["nested"][0] != [results[0].value["index"], 99]
    assert results[0].value != repeated[0].value


def test_immutable_field_choices_keep_their_values():
    choice = ("stable", 42, frozenset({1, 2}))

    @dataclass
    class Model:
        value: object = Field(choices=[choice])

    result = mock(Model, seed=42)

    assert result.value == choice
    assert type(result.value) is tuple
    assert type(result.value[2]) is frozenset


def test_field_choice_copy_errors_are_not_suppressed():
    class Uncopyable:
        def __deepcopy__(self, memo):
            raise TypeError("choice cannot be copied")

    @dataclass
    class Model:
        value: object = Field(choices=[Uncopyable()])

    with pytest.raises(TypeError, match="choice cannot be copied"):
        mock(Model, seed=42)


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


def test_finite_set_and_dict_keys_respect_requested_capacity():
    @dataclass
    class BooleanCollections:
        values: set[bool] = Field(min_length=2, max_length=10)
        mapping: dict[bool, int] = Field(min_length=2, max_length=10)

    @dataclass
    class LiteralCollections:
        values: set[Literal["red", "blue"]] = Field(
            min_length=2,
            max_length=5,
        )
        mapping: dict[Literal["left", "right"], int] = Field(
            min_length=2,
            max_length=5,
        )

    @dataclass
    class EnumCollections:
        values: set[Role] = Field(min_length=2, max_length=5)
        mapping: dict[Role, int] = Field(min_length=2, max_length=5)

    @dataclass
    class OptionalBooleanCollections:
        values: set[bool | None] = Field(min_length=3, max_length=5)
        mapping: dict[bool | None, int] = Field(min_length=3, max_length=5)

    boolean_result = mock(BooleanCollections, seed=42)
    literal_result = mock(LiteralCollections, seed=42)
    enum_result = mock(EnumCollections, seed=42)
    optional_boolean_result = mock(OptionalBooleanCollections, seed=42)

    assert boolean_result.values == {True, False}
    assert set(boolean_result.mapping) == {True, False}
    assert literal_result.values == {"red", "blue"}
    assert set(literal_result.mapping) == {"left", "right"}
    assert enum_result.values == set(Role)
    assert set(enum_result.mapping) == set(Role)
    assert optional_boolean_result.values == {None, True, False}
    assert set(optional_boolean_result.mapping) == {None, True, False}


def test_finite_collection_generation_is_seed_reproducible():
    @dataclass
    class Model:
        values: set[Literal["red", "blue"]]
        mapping: dict[bool, int]

    first = mock(Model, seed=42)
    repeated = mock(Model, seed=42)

    assert first == repeated


def test_finite_cardinality_for_safe_literals_and_enum():
    class AliasedRole(Enum):
        ADMIN = "admin"
        ADMIN_ALIAS = "admin"
        USER = "user"

    assert _finite_cardinality(Literal[1, 2]) == 2
    assert _finite_cardinality(Literal[1, 2] | Literal[2, 3]) == 3
    assert _finite_cardinality(Literal[True, False]) == 2
    assert _finite_cardinality(bool | None) == 3
    assert _finite_cardinality(AliasedRole) == 2


def test_enum_cardinality_does_not_call_custom_hash():
    hash_calls = []

    class SideEffectEnum(Enum):
        FIRST = 1
        ALIAS = 1
        SECOND = 2

        def __hash__(self):
            hash_calls.append(self.name)
            return hash(self.name)

    assert _finite_cardinality(SideEffectEnum) == 2
    assert hash_calls == []


def test_custom_literal_cardinality_is_unknown_without_hash_or_eq():
    class SideEffectLiteral:
        hash_calls = 0
        equality_calls = 0

        def __hash__(self):
            type(self).hash_calls += 1
            return 1

        def __eq__(self, other):
            type(self).equality_calls += 1
            return self is other

    literal_value = SideEffectLiteral()
    literal_type = Literal[literal_value]
    literal_union = literal_type | Literal["safe"]
    SideEffectLiteral.hash_calls = 0
    SideEffectLiteral.equality_calls = 0

    assert _finite_cardinality(literal_type) is None
    assert _finite_cardinality(literal_union) is None
    assert SideEffectLiteral.hash_calls == 0
    assert SideEffectLiteral.equality_calls == 0


def test_finite_collection_rejects_impossible_minimum():
    @dataclass
    class BooleanSet:
        values: set[bool] = Field(min_length=3)

    @dataclass
    class LiteralKeyDict:
        values: dict[Literal["only"], int] = Field(min_length=2)

    with pytest.raises(ValueError, match="exceeds the finite cardinality"):
        mock(BooleanSet, seed=42)

    with pytest.raises(ValueError, match="exceeds the finite cardinality"):
        mock(LiteralKeyDict, seed=42)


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
        match="finite cardinality",
    ):
        mock(ImpossibleSetModel, seed=42)


def test_dict_raises_when_unique_keys_are_impossible():
    with pytest.raises(
        ValueError,
        match="finite cardinality",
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
    assert all(isinstance(address, LaterAddress) for address in result.addresses)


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
    assert all(type(value) in (int, str) for value in result.values)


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

    none_count = sum(mock(Model, seed=seed).value is None for seed in range(1000))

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


@pytest.mark.parametrize(
    ("field_type", "config"),
    [
        (float, {"min_length": 1}),
        (date, {"min": 1}),
        (Role, {"ge": 0}),
        (complex, {"min": 1}),
        (bool, {"min": 0}),
    ],
)
def test_field_rejects_constraints_unsupported_by_the_type(field_type, config):
    with pytest.raises(TypeError):
        generate_value("value", field_type, random.Random(42), config)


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


def test_any_bytearray_and_frozenset_generation_is_seeded_and_constrained():
    @dataclass
    class Model:
        value: Any
        payload: bytearray
        fixed_payload: bytearray = Field(min_length=3, max_length=3)
        fixed_binary: bytes = Field(min_length=2, max_length=2)
        tags: frozenset[Literal["red", "blue", "green"]] = Field(
            min_length=2,
            max_length=2,
        )
        words: frozenset[str] = Field(min_length=2, max_length=2)

    first = mock(Model, seed=42)
    repeated = mock(Model, seed=42)

    assert first == repeated
    assert first.value is None or type(first.value) in (
        bool,
        int,
        float,
        str,
        bytes,
    )
    assert isinstance(first.payload, bytearray)
    assert len(first.payload) == 10
    assert isinstance(first.fixed_payload, bytearray)
    assert len(first.fixed_payload) == 3
    assert isinstance(first.fixed_binary, bytes)
    assert len(first.fixed_binary) == 2
    assert isinstance(first.tags, frozenset)
    assert len(first.tags) == 2
    assert first.tags <= {"red", "blue", "green"}
    assert isinstance(first.words, frozenset)
    assert len(first.words) == 2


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

    values = [mock(Model, seed=seed).value for seed in range(100)]

    assert any(value is None for value in values)
    assert any(type(value) is int for value in values)
    assert all(value is None or type(value) is int for value in values)


def test_nested_union_generates_a_member_type():
    @dataclass
    class Model:
        value: Union[int, Union[str, float]]

    values = [mock(Model, seed=seed).value for seed in range(100)]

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

    results = [mock(Model, seed=seed) for seed in range(100)]

    assert all(result.annotated_value is None or result.annotated_value == 10 for result in results)
    assert all(
        result.overridden_value is None or result.overridden_value == 40 for result in results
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

    results = [mock(Model, seed=seed) for seed in range(100)]

    assert all(
        result.number is None or (type(result.number) in (int, float) and result.number == 7)
        for result in results
    )
    assert all(result.sized is None or len(result.sized) == 4 for result in results)


def test_fractional_numeric_constraint_is_compatible_with_numeric_union():
    @dataclass
    class Model:
        value: Union[int, float] = Field(max=0.5)

    result = mock(Model, seed=1)

    assert isinstance(result.value, (int, float))
    assert result.value <= 0.5


def test_temporal_types_generate_in_dataclass_and_repeat_with_seed():
    @dataclass
    class Model:
        created_at: datetime
        event_date: date
        starts_at: time

    result = mock(Model, seed=42)
    repeated_result = mock(Model, seed=42)

    assert type(result.created_at) is datetime
    assert type(result.event_date) is date
    assert type(result.starts_at) is time
    assert result.created_at.utcoffset() is None
    assert result.starts_at.utcoffset() is None
    assert result == repeated_result


def test_optional_temporal_types_generate_none_or_expected_type():
    @dataclass
    class Model:
        created_at: Optional[datetime]
        event_date: Optional[date]
        starts_at: Optional[time]

    results = [mock(Model, seed=seed) for seed in range(40)]

    for attribute, expected_type in (
        ("created_at", datetime),
        ("event_date", date),
        ("starts_at", time),
    ):
        values = [getattr(result, attribute) for result in results]
        assert all(value is None or type(value) is expected_type for value in values)
        assert any(value is not None for value in values)


def test_union_of_temporal_types_generates_each_member():
    temporal_types = (datetime, date, time)
    union_type = Union[datetime, date, time]

    class BranchRng:
        def __init__(self, selected_type):
            self.selected_type = selected_type

        def choice(self, options):
            assert self.selected_type in options
            return self.selected_type

        def randint(self, minimum, maximum):
            return minimum

        def randrange(self, stop):
            return 0

    values = [
        generate_value(
            "value",
            union_type,
            BranchRng(selected_type),
        )
        for selected_type in temporal_types
    ]

    assert tuple(type(value) for value in values) == temporal_types


def test_annotated_temporal_types_use_builtin_strategies():
    @dataclass
    class Model:
        created_at: Annotated[datetime, Field()]
        event_date: Annotated[date, Field()]
        starts_at: Annotated[time, Field()]

    result = mock(Model, seed=42)
    repeated_result = mock(Model, seed=42)

    assert type(result.created_at) is datetime
    assert type(result.event_date) is date
    assert type(result.starts_at) is time
    assert result == repeated_result


def test_temporal_strategy_date_and_datetime_boundaries():
    class BoundaryRng:
        def __init__(self, maximum):
            self.maximum = maximum

        def randint(self, minimum, maximum):
            return maximum if self.maximum else minimum

    date_strategy = StrategyResolver.resolve("event_date", date)
    datetime_strategy = StrategyResolver.resolve("created_at", datetime)

    assert date_strategy.generate(BoundaryRng(maximum=False)) == date(
        2000,
        1,
        1,
    )
    assert date_strategy.generate(BoundaryRng(maximum=True)) == date(
        2027,
        5,
        19,
    )
    assert datetime_strategy.generate(BoundaryRng(maximum=False)) == datetime(2000, 1, 1)
    assert datetime_strategy.generate(BoundaryRng(maximum=True)) == datetime(
        2027, 5, 19, 23, 59, 59
    )


def test_datetime_strategy_has_second_precision():
    class BoundaryRng:
        def randint(self, minimum, maximum):
            return (minimum + maximum) // 2

    value = StrategyResolver.resolve(
        "created_at",
        datetime,
    ).generate(BoundaryRng())

    assert value.microsecond == 0


def test_time_strategy_generates_component_boundaries():
    class BoundaryRng:
        def __init__(self, maximum):
            self.maximum = maximum

        def randrange(self, stop):
            return stop - 1 if self.maximum else 0

    strategy = StrategyResolver.resolve("starts_at", time)

    assert strategy.generate(BoundaryRng(maximum=False)) == time(
        0,
        0,
        0,
        0,
    )
    assert strategy.generate(BoundaryRng(maximum=True)) == time(
        23,
        59,
        59,
        999999,
    )


def test_field_accepts_timezone_aware_temporal_values():
    aware_datetime = datetime(
        2024,
        6,
        1,
        12,
        30,
        tzinfo=timezone.utc,
    )
    aware_time = time(
        12,
        30,
        tzinfo=timezone.utc,
    )

    @dataclass
    class Model:
        starts_at: time = Field(choices=[aware_time])
        created_at: datetime = Field(default=aware_datetime)

    result = mock(Model, seed=42)

    assert result.created_at == aware_datetime
    assert result.created_at.utcoffset() == timedelta(0)
    assert result.starts_at == aware_time
    assert result.starts_at.utcoffset() == timedelta(0)


class FixedDecimalRng:
    def __init__(self, sign, coefficient, scale):
        self.sign = sign
        self.values = iter((coefficient, scale))

    def choice(self, options):
        assert self.sign in options
        return self.sign

    def randint(self, minimum, maximum):
        value = next(self.values)
        assert minimum <= value <= maximum
        return value


@pytest.mark.parametrize(
    "sign, coefficient, scale, expected",
    [
        (1, 999_999, 0, "999999"),
        (-1, 999_999, 0, "-999999"),
        (0, 1, 3, "0.000"),
        (1, 12_345, 2, "123.45"),
        (-1, 1, 4, "-0.0001"),
    ],
)
def test_decimal_strategy_generates_exact_signed_values(
    sign,
    coefficient,
    scale,
    expected,
):
    strategy = StrategyResolver.resolve("amount", Decimal)
    result = strategy.generate(FixedDecimalRng(sign, coefficient, scale))

    assert type(result) is Decimal
    assert result == Decimal(expected)
    assert result.as_tuple().exponent == -scale


def test_decimal_strategy_constructs_decimal_from_string(monkeypatch):
    import smartmock.strategies as strategy_module

    original_decimal = Decimal
    constructor_arguments = []

    def decimal_from_string(value):
        assert isinstance(value, str)
        constructor_arguments.append(value)
        return original_decimal(value)

    monkeypatch.setattr(
        strategy_module,
        "Decimal",
        decimal_from_string,
    )

    result = StrategyResolver.resolve("amount", Decimal).generate(FixedDecimalRng(1, 12_345, 2))

    assert result == original_decimal("123.45")
    assert constructor_arguments == ["12345e-2"]


def test_decimal_generation_for_dataclass():
    @dataclass
    class Model:
        amount: Decimal

    result = mock(Model, seed=42)

    assert type(result.amount) is Decimal
    assert Decimal("-999999") <= result.amount <= Decimal("999999")
    assert result == mock(Model, seed=42)


def test_decimal_works_with_optional_and_union():
    from unittest.mock import Mock

    @dataclass
    class OptionalModel:
        amount: Optional[Decimal]

    none_rng = Mock()
    none_rng.random.return_value = 0.0
    assert mock(OptionalModel, _rng=none_rng).amount is None

    decimal_rng = Mock()
    decimal_rng.random.return_value = 0.9
    decimal_rng.choice.side_effect = [Decimal, 1]
    decimal_rng.randint.side_effect = [12_345, 2]
    optional_value = mock(OptionalModel, _rng=decimal_rng).amount
    assert optional_value == Decimal("123.45")

    @dataclass
    class UnionModel:
        amount: Union[Decimal, int]

    union_decimal_rng = Mock()
    union_decimal_rng.choice.side_effect = [Decimal, -1]
    union_decimal_rng.randint.side_effect = [12_345, 2]
    decimal_value = mock(UnionModel, _rng=union_decimal_rng).amount
    assert type(decimal_value) is Decimal
    assert decimal_value == Decimal("-123.45")

    union_int_rng = Mock()
    union_int_rng.choice.return_value = int
    union_int_rng.randint.return_value = 18
    integer_value = mock(UnionModel, _rng=union_int_rng).amount
    assert type(integer_value) is int
    assert integer_value == 18


def test_annotated_decimal_uses_builtin_strategy():
    @dataclass
    class Model:
        amount: Annotated[Decimal, Field()]

    result = mock(Model, seed=42)

    assert type(result.amount) is Decimal


def test_decimal_field_default_factory_and_choices():
    @dataclass
    class Model:
        chosen: Decimal = Field(
            choices=[
                Decimal("1.20"),
                Decimal("3.40"),
            ]
        )
        defaulted: Decimal = Field(default=Decimal("5.60"))
        created: Decimal = Field(factory=lambda: Decimal("7.80"))

    result = mock(Model, seed=42)

    assert result.chosen in (Decimal("1.20"), Decimal("3.40"))
    assert result.defaulted == Decimal("5.60")
    assert result.created == Decimal("7.80")


def _simulate_missing_faker(monkeypatch):
    import builtins
    import sys

    original_import = builtins.__import__
    monkeypatch.setitem(sys.modules, "faker", None)

    def import_without_faker(
        name,
        globals=None,
        locals=None,
        fromlist=(),
        level=0,
    ):
        if name == "faker" or name.startswith("faker."):
            raise ModuleNotFoundError(
                "No module named 'faker'",
                name="faker",
            )

        return original_import(
            name,
            globals,
            locals,
            fromlist,
            level,
        )

    monkeypatch.setattr(
        builtins,
        "__import__",
        import_without_faker,
    )


def test_smartmock_import_does_not_require_faker(monkeypatch):
    import importlib

    import smartmock

    _simulate_missing_faker(monkeypatch)

    importlib.reload(smartmock)


def test_default_generation_works_without_faker(monkeypatch):
    @dataclass
    class Model:
        name: str
        email: str

    _simulate_missing_faker(monkeypatch)

    result = mock(Model, seed=42)

    assert " " in result.name
    assert "@" in result.email


def test_explicit_faker_mode_reports_missing_dependency(monkeypatch):
    @dataclass
    class Model:
        name: str

    _simulate_missing_faker(monkeypatch)

    with pytest.raises(
        ImportError,
        match=r"pip install smartmock\[faker\]",
    ):
        mock(Model, seed=42, use_faker=True)


def test_field_configuration_keeps_precedence_in_faker_mode(monkeypatch):
    @dataclass
    class Model:
        username: str = Field(min_length=8, max_length=8)
        email: str = Field(choices=["configured@example.com"])
        name: str = Field(default="Configured Name")

    _simulate_missing_faker(monkeypatch)

    result = mock(Model, seed=42, use_faker=True)

    assert len(result.username) == 8
    assert result.name == "Configured Name"
    assert result.email == "configured@example.com"


def test_faker_provider_mapping_for_supported_field_names(monkeypatch):
    import sys
    from types import ModuleType

    @dataclass
    class Contact:
        name: str
        first_name: str
        last_name: str
        email: str
        address: str
        city: str
        country: str
        phone: str
        company: str
        job: str
        username: str

    class StubFaker:
        def seed_instance(self, seed):
            assert isinstance(seed, int)

        def __getattr__(self, provider):
            return lambda: provider

    faker_module = ModuleType("faker")
    faker_module.Faker = StubFaker
    monkeypatch.setitem(sys.modules, "faker", faker_module)

    result = mock(Contact, seed=42, use_faker=True)

    assert result.name == "name"
    assert result.first_name == "first_name"
    assert result.last_name == "last_name"
    assert result.email == "email"
    assert result.address == "address"
    assert result.city == "city"
    assert result.country == "country"
    assert result.phone == "phone_number"
    assert result.company == "company"
    assert result.job == "job"
    assert result.username == "user_name"


def test_faker_generation_for_dataclass_is_seed_reproducible():
    pytest.importorskip("faker")

    @dataclass
    class Contact:
        name: str
        email: str
        address: str
        phone: str

    result = mock(Contact, seed=42, use_faker=True)

    assert result == mock(Contact, seed=42, use_faker=True)
    assert all(
        isinstance(value, str) and value
        for value in (
            result.name,
            result.email,
            result.address,
            result.phone,
        )
    )
    assert "@" in result.email
    assert len(result.name.split()) >= 2
    assert any(character.isdigit() for character in result.phone)
