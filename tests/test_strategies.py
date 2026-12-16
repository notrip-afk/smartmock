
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