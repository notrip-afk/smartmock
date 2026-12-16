from __future__ import annotations

import random
import subprocess
import sys
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Optional, Union

import pytest

from smartmock import mock


@dataclass
class FakerProvidersModel:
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


@dataclass
class FakerProfile:
    first_name: str
    email: str


@dataclass
class FakerCompany:
    company: str
    job: str


@dataclass
class FakerAddress:
    city: str
    country: str


@dataclass
class FakerOptionalHolder:
    profile: Optional[FakerProfile]


@dataclass
class FakerUnionHolder:
    value: Union[FakerProfile, FakerCompany, FakerAddress]


@dataclass
class FakerLeaf:
    first_name: str
    email: str


@dataclass
class FakerMiddle:
    leaf: FakerLeaf
    company: str


@dataclass
class FakerRoot:
    middle: FakerMiddle
    job: str


class ControlledUnionRng(random.Random):
    def __init__(self, selected_type: type):
        super().__init__(12345)
        self.selected_type = selected_type

    def random(self) -> float:
        return 0.99

    def choice(self, sequence):
        if (
            self.selected_type in sequence
            and all(isinstance(item, type) for item in sequence)
        ):
            return self.selected_type

        return super().choice(sequence)


def test_real_faker_providers_return_strings_for_all_supported_fields():
    pytest.importorskip("faker")

    result = mock(FakerProvidersModel, seed=42, use_faker=True)

    assert all(
        isinstance(getattr(result, item.name), str)
        for item in fields(FakerProvidersModel)
    )


def test_faker_reproducibility_isolated_across_seeded_calls(monkeypatch):
    faker_module = pytest.importorskip("faker")
    original_faker = faker_module.Faker
    instances = []
    generated_seeds = []

    def tracking_faker(*args, **kwargs):
        instance = original_faker(*args, **kwargs)
        instances.append(instance)
        original_seed_instance = instance.seed_instance

        def track_seed_instance(seed):
            generated_seeds.append(seed)
            return original_seed_instance(seed)

        instance.seed_instance = track_seed_instance
        return instance

    monkeypatch.setattr(faker_module, "Faker", tracking_faker)

    first = mock(FakerProfile, seed=17, use_faker=True)
    mock(FakerProfile, seed=29, use_faker=True)
    repeated = mock(FakerProfile, seed=17, use_faker=True)

    assert first == repeated
    assert len(instances) == 6
    assert len({id(instance) for instance in instances}) == 6
    assert generated_seeds[:2] == generated_seeds[4:]
    assert generated_seeds[:2] != generated_seeds[2:4]


def test_optional_dataclass_uses_faker_when_controlled_rng_selects_it():
    pytest.importorskip("faker")

    result = mock(
        FakerOptionalHolder,
        use_faker=True,
        _rng=ControlledUnionRng(FakerProfile),
    )

    assert isinstance(result.profile, FakerProfile)
    assert isinstance(result.profile.first_name, str)
    assert isinstance(result.profile.email, str)


@pytest.mark.parametrize(
    "selected_type",
    [FakerProfile, FakerCompany, FakerAddress],
)
def test_union_of_dataclasses_uses_faker_for_each_controlled_branch(
    selected_type,
):
    pytest.importorskip("faker")

    result = mock(
        FakerUnionHolder,
        use_faker=True,
        _rng=ControlledUnionRng(selected_type),
    )

    assert type(result.value) is selected_type
    assert all(
        isinstance(getattr(result.value, item.name), str)
        for item in fields(selected_type)
    )


def test_nested_faker_generation_preserves_seed_at_every_level():
    pytest.importorskip("faker")

    first = mock(FakerRoot, seed=17, use_faker=True)
    mock(FakerRoot, seed=29, use_faker=True)
    repeated = mock(FakerRoot, seed=17, use_faker=True)

    assert first == repeated
    assert isinstance(first.middle.leaf.first_name, str)
    assert isinstance(first.middle.leaf.email, str)
    assert isinstance(first.middle.company, str)
    assert isinstance(first.job, str)


def test_unsupported_field_name_uses_standard_string_generation(monkeypatch):
    monkeypatch.setitem(sys.modules, "faker", None)

    @dataclass
    class Model:
        description: str

    standard = mock(Model, seed=42)
    faker_enabled = mock(Model, seed=42, use_faker=True)

    assert faker_enabled == standard
    assert len(faker_enabled.description) == 10


def test_standard_string_generation_is_unchanged_without_faker_flag():
    @dataclass
    class Model:
        name: str
        email: str
        description: str

    default_result = mock(Model, seed=42)
    explicit_false_result = mock(Model, seed=42, use_faker=False)

    assert default_result == explicit_false_result
    assert " " in default_result.name
    assert "@" in default_result.email
    assert len(default_result.description) == 10


def test_smartmock_imports_in_clean_subprocess_without_faker():
    code = """
import sys
sys.modules["faker"] = None
import smartmock
assert callable(smartmock.mock)
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
