import random

from smartmock import StrategyResolver
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from uuid import UUID

import pytest

from smartmock import Field, mock


@dataclass
class User:
    id: int
    name: str
    email: str
    age: int
    is_active: bool


def test_mock_creates_dataclass():
    user = mock(User)

    assert isinstance(user, User)


def test_mock_generates_correct_types():
    user = mock(User)

    assert isinstance(user.id, int)
    assert isinstance(user.name, str)
    assert isinstance(user.email, str)
    assert isinstance(user.age, int)
    assert isinstance(user.is_active, bool)


def test_mock_generates_smart_fields():
    user = mock(User)

    assert " " in user.name
    assert "@" in user.email
    assert 18 <= user.age <= 90


def test_mock_rejects_non_dataclass():
    with pytest.raises(TypeError):
        mock(dict)

def test_name_strategy_requires_string_type():
    @dataclass
    class Model:
        name: int

    result = mock(Model, seed=42)

    assert isinstance(result.name, int)

def test_age_strategy_requires_integer_type():
    @dataclass
    class Model:
        age: str

    result = mock(Model, seed=42)

    assert isinstance(result.age, str)


def test_email_strategy_is_used_for_string():
    @dataclass
    class Model:
        email: str

    result = mock(Model, seed=42)

    assert "@" in result.email


from smartmock.strategies import Strategy


class PhoneStrategy(Strategy):
    def generate(self, rng=None):
        return "+79991234567"


class CustomIntStrategy(Strategy):
    def generate(self, rng=None):
        return 999


def test_register_custom_field_strategy():
    @dataclass
    class Model:
        phone: str

    StrategyResolver.register(
        str,
        PhoneStrategy,
        field_name="phone",
    )

    try:
        result = mock(Model, seed=42)
        assert result.phone == "+79991234567"
    finally:
        StrategyResolver.unregister(
            str,
            field_name="phone",
        )


def test_register_custom_type_strategy():
    @dataclass
    class Model:
        value: int

    StrategyResolver.register(int, CustomIntStrategy)

    try:
        result = mock(Model, seed=42)
        assert result.value == 999
    finally:
        StrategyResolver.unregister(int)


def test_custom_field_strategy_overrides_builtin():
    @dataclass
    class Model:
        email: str

    StrategyResolver.register(
        str,
        PhoneStrategy,
        field_name="email",
    )

    try:
        result = mock(Model, seed=42)
        assert result.email == "+79991234567"
    finally:
        StrategyResolver.unregister(
            str,
            field_name="email",
        )


def test_unregister_returns_false_for_missing_strategy():
    assert StrategyResolver.unregister(float) is False


def test_register_rejects_invalid_strategy():
    with pytest.raises(TypeError):
        StrategyResolver.register(str, str)


def test_register_rejects_invalid_field_type():
    with pytest.raises(TypeError):
        StrategyResolver.register("str", PhoneStrategy)


def test_register_rejects_empty_field_name():
    with pytest.raises(ValueError):
        StrategyResolver.register(
            str,
            PhoneStrategy,
            field_name=" ",
        )


def test_register_overwrites_existing_type_strategy():
    class ReplacementIntStrategy(Strategy):
        def generate(self, rng=None):
            return 123

    @dataclass
    class Model:
        value: int

    StrategyResolver.register(int, CustomIntStrategy)
    StrategyResolver.register(int, ReplacementIntStrategy)

    try:
        result = mock(Model, seed=42)
        assert result.value == 123
    finally:
        StrategyResolver.unregister(int)


def test_strategy_resolution_priority():
    class CustomStrStrategy(Strategy):
        def generate(self, rng=None):
            return "custom type"

    class CustomFieldStrStrategy(Strategy):
        def generate(self, rng=None):
            return "custom field"

    @dataclass
    class Model:
        email: str
        label: str
        plain: str
        age: int
        value: int

    StrategyResolver.register(str, CustomStrStrategy)
    StrategyResolver.register(
        str,
        CustomFieldStrStrategy,
        field_name="email",
    )
    StrategyResolver.register(
        str,
        CustomFieldStrStrategy,
        field_name="label",
    )
    StrategyResolver.register(int, CustomIntStrategy)

    try:
        result = mock(Model, seed=42)

        assert result.email == "custom field"
        assert result.label == "custom field"
        assert result.plain == "custom type"
        assert 18 <= result.age <= 90
        assert result.value == 999
    finally:
        StrategyResolver.unregister(str)
        StrategyResolver.unregister(str, field_name="email")
        StrategyResolver.unregister(str, field_name="label")
        StrategyResolver.unregister(int)


def test_missing_strategy_raises_value_error():
    @dataclass
    class Model:
        value: complex

    with pytest.raises(ValueError) as error:
        mock(Model, seed=42)

    assert str(error.value) == (
        "No strategy found for field 'value' "
        "with type <class 'complex'>"
    )


def test_smartmock_public_imports_and_all():
    import smartmock

    assert smartmock.mock is mock
    assert smartmock.StrategyResolver is StrategyResolver
    assert callable(smartmock.Field)
    assert smartmock.__all__ == ["mock", "Field", "StrategyResolver"]


def test_user_strategy_exceptions_are_propagated():
    class FailingStrategy(Strategy):
        def generate(self, rng=None):
            raise RuntimeError("custom strategy failed")

    @dataclass
    class Model:
        value: complex

    StrategyResolver.register(complex, FailingStrategy)

    try:
        with pytest.raises(
            RuntimeError,
            match="custom strategy failed",
        ):
            mock(Model, seed=42)
    finally:
        StrategyResolver.unregister(complex)


def test_custom_strategy_mutable_results_are_not_copied():
    class MutableValue:
        pass

    shared_value = MutableValue()

    class MutableValueStrategy(Strategy):
        def generate(self, rng=None):
            return shared_value

    @dataclass
    class Model:
        value: MutableValue

    StrategyResolver.register(MutableValue, MutableValueStrategy)

    try:
        first = mock(Model, seed=42)
        second = mock(Model, seed=43)
    finally:
        StrategyResolver.unregister(MutableValue)

    assert first.value is shared_value
    assert second.value is shared_value


def test_custom_time_strategy_overrides_builtin_strategy():
    from datetime import datetime, time, timezone

    class CustomTimeStrategy(Strategy):
        def generate(self, rng=None):
            return time(9, 30, tzinfo=timezone.utc)

    class CustomDateTimeStrategy(Strategy):
        def generate(self, rng=None):
            return datetime(2024, 6, 1, 9, 30, tzinfo=timezone.utc)

    @dataclass
    class Model:
        starts_at: time
        created_at: datetime

    StrategyResolver.register(time, CustomTimeStrategy)
    StrategyResolver.register(datetime, CustomDateTimeStrategy)

    try:
        result = mock(Model, seed=42)
        assert result.starts_at == time(9, 30, tzinfo=timezone.utc)
        assert result.created_at == datetime(
            2024,
            6,
            1,
            9,
            30,
            tzinfo=timezone.utc,
        )
    finally:
        StrategyResolver.unregister(time)
        StrategyResolver.unregister(datetime)


def test_custom_decimal_strategy_overrides_builtin_strategy():
    class CustomDecimalStrategy(Strategy):
        def generate(self, rng=None):
            return Decimal("73.01")

    @dataclass
    class Model:
        amount: Decimal

    StrategyResolver.register(Decimal, CustomDecimalStrategy)

    try:
        result = mock(Model, seed=42)
        assert result.amount == Decimal("73.01")
    finally:
        StrategyResolver.unregister(Decimal)


def test_custom_strategies_override_faker_strategies():
    class CustomTypeStrStrategy(Strategy):
        def generate(self, rng=None):
            return "custom type"

    class CustomFieldStrStrategy(Strategy):
        def generate(self, rng=None):
            return "custom field"

    @dataclass
    class Model:
        name: str
        email: str

    StrategyResolver.register(str, CustomTypeStrStrategy)
    StrategyResolver.register(
        str,
        CustomFieldStrStrategy,
        field_name="email",
    )

    try:
        result = mock(Model, seed=42, use_faker=True)

        assert result.name == "custom type"
        assert result.email == "custom field"
    finally:
        StrategyResolver.unregister(str)
        StrategyResolver.unregister(str, field_name="email")


def test_custom_enum_and_uuid_strategies_support_nested_optional_and_union():
    class Status(Enum):
        PENDING = "pending"
        ACTIVE = "active"

    class StatusStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return rng.choice(list(Status))

    class UUIDValueStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return UUID(int=rng.getrandbits(128), version=4)

    class BranchRng(random.Random):
        def __init__(self, selected_type):
            super().__init__(867)
            self.selected_type = selected_type

        def random(self):
            return 0.99

        def choice(self, sequence):
            if (
                self.selected_type in sequence
                and all(isinstance(item, type) for item in sequence)
            ):
                return self.selected_type
            return super().choice(sequence)

    @dataclass
    class Inner:
        status: Status
        identifier: UUID

    @dataclass
    class Model:
        inner: Inner
        optional_status: Status | None
        selected: Status | UUID

    StrategyResolver.register(Status, StatusStrategy)
    StrategyResolver.register(UUID, UUIDValueStrategy)

    try:
        for selected_type, expected_status_calls, expected_uuid_calls in (
            (Status, 3, 1),
            (UUID, 2, 2),
        ):
            StatusStrategy.calls = 0
            UUIDValueStrategy.calls = 0

            first = mock(Model, _rng=BranchRng(selected_type))
            assert StatusStrategy.calls == expected_status_calls
            assert UUIDValueStrategy.calls == expected_uuid_calls

            repeated = mock(Model, _rng=BranchRng(selected_type))

            assert first == repeated
            assert StatusStrategy.calls == expected_status_calls * 2
            assert UUIDValueStrategy.calls == expected_uuid_calls * 2
            assert first.inner.status in set(Status)
            assert isinstance(first.inner.identifier, UUID)
            assert isinstance(first.optional_status, Status)
            assert isinstance(first.selected, selected_type)
    finally:
        StrategyResolver.unregister(Status)
        StrategyResolver.unregister(UUID)


def test_field_configuration_and_named_custom_strategy_keep_priority():
    class Status(Enum):
        DEFAULT = "default"
        TYPE = "type"
        FIELD = "field"

    class TypeStatusStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return Status.TYPE

    class FieldStatusStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return Status.FIELD

    class UUIDStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return UUID(int=1)

    @dataclass
    class Model:
        configured: Status = Field(choices=[Status.DEFAULT])
        identifier: UUID = Field(default=UUID(int=2))
        named_status: Status = Status.DEFAULT

    StrategyResolver.register(Status, TypeStatusStrategy)
    StrategyResolver.register(UUID, UUIDStrategy)
    StrategyResolver.register(
        Status,
        FieldStatusStrategy,
        field_name="named_status",
    )

    try:
        result = mock(Model, seed=42)
    finally:
        StrategyResolver.unregister(Status)
        StrategyResolver.unregister(UUID)
        StrategyResolver.unregister(
            Status,
            field_name="named_status",
        )

    assert result.configured is Status.DEFAULT
    assert result.identifier == UUID(int=2)
    assert result.named_status is Status.FIELD
    assert TypeStatusStrategy.calls == 0
    assert UUIDStrategy.calls == 0
    assert FieldStatusStrategy.calls == 1


def test_unregister_enum_and_uuid_strategies_restores_builtins():
    class Status(Enum):
        CUSTOM = "custom"
        OTHER = "other"

    custom_uuid = UUID(int=99)

    class StatusStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return Status.CUSTOM

    class UUIDValueStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return custom_uuid

    @dataclass
    class Model:
        status: Status
        identifier: UUID

    StrategyResolver.register(Status, StatusStrategy)
    StrategyResolver.register(UUID, UUIDValueStrategy)

    try:
        custom = mock(Model, seed=42)
    finally:
        assert StrategyResolver.unregister(Status)
        assert StrategyResolver.unregister(UUID)

    built_in = mock(Model, seed=42)
    repeated = mock(Model, seed=42)

    assert custom.status is Status.CUSTOM
    assert custom.identifier == custom_uuid
    assert isinstance(built_in.status, Status)
    assert isinstance(built_in.identifier, UUID)
    assert built_in == repeated
    assert StatusStrategy.calls == 1
    assert UUIDValueStrategy.calls == 1
