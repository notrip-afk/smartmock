import random
from dataclasses import dataclass
from typing import TypedDict

import pytest

from smartmock import Field, StrategyResolver, mock
from smartmock.strategies import Strategy


@dataclass
class BatchRecord:
    record_id: int
    labels: list[int] = Field(factory=list)


@dataclass
class BatchChild:
    value: int


@dataclass
class BatchParent:
    child: BatchChild


class BatchTypedRecord(TypedDict):
    record_id: int
    name: str


@dataclass
class FakerBatchRecord:
    first_name: str
    email: str


@dataclass
class BatchCustomRecord:
    name: str


class BatchNameStrategy(Strategy):
    calls = 0

    def generate(self, rng=None) -> str:
        type(self).calls += 1
        return f"custom-{type(self).calls}"


def test_default_and_count_one_keep_scalar_return_behavior():
    default_result = mock(BatchRecord, seed=42)
    count_one_result = mock(BatchRecord, count=1, seed=42)
    positional_seed_result = mock(BatchRecord, 42)

    assert isinstance(default_result, BatchRecord)
    assert count_one_result == default_result
    assert positional_seed_result == default_result


def test_count_generates_requested_number_of_dataclass_instances():
    result = mock(BatchRecord, count=10, seed=42)

    assert isinstance(result, list)
    assert len(result) == 10
    assert all(isinstance(item, BatchRecord) for item in result)


def test_batch_objects_and_factory_values_are_independent():
    result = mock(BatchRecord, count=3, seed=42)

    assert len({id(item) for item in result}) == 3
    assert len({id(item.labels) for item in result}) == 3


@pytest.mark.parametrize("count", [0, -1])
def test_non_positive_count_raises_value_error(count):
    with pytest.raises(ValueError, match="count must be a positive integer"):
        mock(BatchRecord, count=count)


@pytest.mark.parametrize("count", [True, False, 1.5, "2", None])
def test_non_integer_count_raises_type_error(count):
    with pytest.raises(TypeError, match="count must be an integer"):
        mock(BatchRecord, count=count)


def test_batch_uses_one_continuous_rng_for_all_objects():
    expected_rng = random.Random(42)
    expected = [
        mock(BatchRecord, _rng=expected_rng)
        for _ in range(5)
    ]

    result = mock(BatchRecord, count=5, seed=42)

    assert result == expected


def test_batch_seed_is_reproducible_and_changes_with_seed():
    first = mock(BatchRecord, count=10, seed=42)
    repeated = mock(BatchRecord, count=10, seed=42)
    different_seed = mock(BatchRecord, count=10, seed=43)

    assert first == repeated
    assert first != different_seed


def test_batch_supports_nested_dataclasses():
    result = mock(BatchParent, count=3, seed=42)

    assert all(isinstance(item.child, BatchChild) for item in result)
    assert len({id(item.child) for item in result}) == 3


def test_batch_supports_typed_dict_and_returns_distinct_dicts():
    result = mock(BatchTypedRecord, count=4, seed=42)

    assert len(result) == 4
    assert all(type(item) is dict for item in result)
    assert all(set(item) == {"record_id", "name"} for item in result)
    assert len({id(item) for item in result}) == 4


def test_batch_preserves_custom_strategy_and_faker_priority():
    BatchNameStrategy.calls = 0
    StrategyResolver.register(
        str,
        BatchNameStrategy,
        field_name="name",
    )

    try:
        result = mock(
            BatchCustomRecord,
            count=3,
            seed=42,
            use_faker=True,
        )
    finally:
        StrategyResolver.unregister(str, field_name="name")
        BatchNameStrategy.calls = 0

    assert [item.name for item in result] == [
        "custom-1",
        "custom-2",
        "custom-3",
    ]


def test_batch_supports_faker():
    pytest.importorskip("faker")

    result = mock(
        FakerBatchRecord,
        count=5,
        seed=42,
        use_faker=True,
    )
    repeated = mock(
        FakerBatchRecord,
        count=5,
        seed=42,
        use_faker=True,
    )

    assert len(result) == 5
    assert result == repeated
    assert all(
        isinstance(item.first_name, str)
        and isinstance(item.email, str)
        for item in result
    )
