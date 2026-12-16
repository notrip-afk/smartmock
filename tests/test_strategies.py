from smartmock import StrategyResolver
from dataclasses import dataclass

import pytest

from smartmock import mock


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
