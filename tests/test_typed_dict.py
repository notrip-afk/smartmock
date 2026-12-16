from __future__ import annotations

import random
import typing
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Optional, TypedDict, Union

import pytest

from smartmock import Field, StrategyResolver, mock
from smartmock.strategies import Strategy


Required = getattr(typing, "Required", None)
NotRequired = getattr(typing, "NotRequired", None)

if Required is None or NotRequired is None:
    try:
        from typing_extensions import NotRequired, Required
    except ImportError:
        pass


class BasicUser(TypedDict):
    id: int
    name: str
    email: str
    age: int


class OptionalValues(TypedDict, total=False):
    city: Literal["Paris"]
    country: Literal["Tokyo"]


class BaseRecord(TypedDict):
    id: int


class InheritedRecord(BaseRecord, total=False):
    name: str
    email: str


class NestedAddress(TypedDict):
    city: str
    postal_code: int


class NestedUser(TypedDict):
    name: str
    address: NestedAddress


class AnnotatedRecord(TypedDict):
    count: Annotated[int, Field(min=7, max=7)]
    code: Annotated[str, Field(min_length=6, max_length=6)]
    status: Literal["ready", "pending"]


class TypedUnionRecord(TypedDict):
    value: Union[int, str]
    maybe_value: Optional[int]


class TemporalDecimalRecord(TypedDict):
    created_at: datetime
    amount: Decimal


class RecursiveRecord(TypedDict):
    child: RecursiveRecord


@dataclass
class DataclassPayload:
    value: int


class TypedDictWithDataclass(TypedDict):
    payload: DataclassPayload


@dataclass
class DataclassWithTypedDict:
    record: TypedDictWithDataclass


class RecursiveMixedTypedDict(TypedDict):
    node: RecursiveMixedDataclass


@dataclass
class RecursiveMixedDataclass:
    record: RecursiveMixedTypedDict


class FakerRecord(TypedDict):
    first_name: str
    email: str


class FixedRandomRng(random.Random):
    def __init__(
        self,
        random_values: tuple[float, ...] = (),
        selected_type: type | None = None,
    ):
        super().__init__(123)
        self.random_values = iter(random_values)
        self.selected_type = selected_type

    def random(self) -> float:
        return next(self.random_values, 0.99)

    def getrandbits(self, k: int) -> int:
        return super().getrandbits(k)

    def choice(self, sequence):
        if (
            self.selected_type in sequence
            and all(isinstance(item, type) for item in sequence)
        ):
            return self.selected_type

        return super().choice(sequence)


def test_basic_typeddict_generates_required_fields_as_plain_dict():
    result = mock(BasicUser, seed=42)

    assert type(result) is dict
    assert set(result) == {"id", "name", "email", "age"}
    assert isinstance(result["id"], int)
    assert isinstance(result["name"], str)
    assert isinstance(result["email"], str)
    assert isinstance(result["age"], int)


def test_total_false_optional_keys_follow_seeded_presence_choices():
    included = mock(
        OptionalValues,
        _rng=FixedRandomRng((0.1, 0.1)),
    )
    omitted = mock(
        OptionalValues,
        _rng=FixedRandomRng((0.9, 0.9)),
    )

    assert set(included) == {"city", "country"}
    assert omitted == {}


def test_inherited_typeddict_generates_parent_fields():
    result = mock(InheritedRecord, seed=42)

    assert "id" in result
    assert isinstance(result["id"], int)
    assert set(result) <= {"id", "name", "email"}


@pytest.mark.skipif(
    Required is None or NotRequired is None,
    reason="Required and NotRequired need typing or typing_extensions",
)
def test_required_and_notrequired_override_total_false_with_future_annotations():
    class MixedRecord(TypedDict, total=False):
        required: Required[Annotated[int, Field(min=9, max=9)]]
        optional: Literal["optional"]
        explicitly_optional: NotRequired[Literal["explicit"]]

    result = mock(
        MixedRecord,
        _rng=FixedRandomRng((0.1, 0.9)),
    )

    assert result["required"] == 9
    assert "optional" not in result
    assert isinstance(result["explicitly_optional"], str)


@pytest.mark.skipif(
    NotRequired is None,
    reason="NotRequired needs typing or typing_extensions",
)
def test_notrequired_overrides_total_true_with_future_annotations():
    class MixedRecord(TypedDict):
        required: int
        optional: NotRequired[str]

    result = mock(
        MixedRecord,
        _rng=FixedRandomRng((0.9,)),
    )

    assert set(result) == {"required"}


def test_nested_typeddicts_generate_recursively():
    result = mock(NestedUser, seed=42)

    assert isinstance(result["address"], dict)
    assert set(result["address"]) == {"city", "postal_code"}
    assert isinstance(result["address"]["city"], str)
    assert isinstance(result["address"]["postal_code"], int)


def test_dataclass_and_typed_dict_share_nesting_limit_safely():
    result = mock(DataclassWithTypedDict, seed=42)

    assert isinstance(result.record, dict)
    assert isinstance(result.record["payload"], DataclassPayload)
    assert isinstance(result.record["payload"].value, int)


def test_mixed_recursive_dataclass_and_typed_dict_stop_at_depth_limit():
    with pytest.raises(
        ValueError,
        match="Maximum (?:dataclass|TypedDict) nesting depth",
    ):
        mock(RecursiveMixedDataclass, seed=42)


def test_annotated_literal_optional_and_union_types_are_supported():
    annotated = mock(AnnotatedRecord, seed=42)
    union = mock(
        TypedUnionRecord,
        _rng=FixedRandomRng((0.9,), selected_type=str),
    )

    assert annotated["count"] == 7
    assert len(annotated["code"]) == 6
    assert annotated["status"] in {"ready", "pending"}
    assert isinstance(union["value"], str)
    assert union["maybe_value"] is None or isinstance(
        union["maybe_value"],
        int,
    )


def test_typed_union_can_generate_each_member_deterministically():
    integer_result = mock(
        TypedUnionRecord,
        _rng=FixedRandomRng(
            (0.9,),
            selected_type=int,
        ),
    )
    string_result = mock(
        TypedUnionRecord,
        _rng=FixedRandomRng(
            (0.9,),
            selected_type=str,
        ),
    )

    assert isinstance(integer_result["value"], int)
    assert isinstance(string_result["value"], str)


def test_datetime_and_decimal_fields_use_existing_strategies():
    result = mock(TemporalDecimalRecord, seed=42)

    assert isinstance(result["created_at"], datetime)
    assert isinstance(result["amount"], Decimal)


def test_typed_dict_user_strategy_is_resolved_by_field_name():
    class CustomNameStrategy(Strategy):
        def generate(self, rng=None):
            return "custom name"

    class NameRecord(TypedDict):
        name: str

    StrategyResolver.register(
        str,
        CustomNameStrategy,
        field_name="name",
    )

    try:
        result = mock(NameRecord, seed=42, use_faker=True)
    finally:
        StrategyResolver.unregister(str, field_name="name")

    assert result["name"] == "custom name"


def test_typed_dict_seed_is_reproducible_across_intervening_calls():
    first = mock(OptionalValues, seed=42)
    mock(OptionalValues, seed=7)
    repeated = mock(OptionalValues, seed=42)

    assert first == repeated


def test_typed_dict_recursion_stops_at_a_documented_limit():
    with pytest.raises(
        ValueError,
        match="Maximum TypedDict nesting depth",
    ):
        mock(RecursiveRecord, seed=42)


def test_typed_dict_uses_faker_for_supported_string_fields():
    pytest.importorskip("faker")

    result = mock(FakerRecord, seed=42, use_faker=True)

    assert isinstance(result["first_name"], str)
    assert isinstance(result["email"], str)
    assert "@" in result["email"]
    assert result == mock(FakerRecord, seed=42, use_faker=True)
