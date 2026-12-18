from __future__ import annotations

import math
import subprocess
import sys
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict
from uuid import UUID

import pytest

from smartmock import Field as SmartmockField
from smartmock import StrategyResolver, mock
from smartmock.strategies import Strategy

try:
    from pydantic import (
        AliasChoices,
        BaseModel,
        ConfigDict,
    )
    from pydantic import Field as PydanticField
except ImportError:
    AliasChoices = None
    BaseModel = None
    ConfigDict = None
    PydanticField = None

if BaseModel is not None:
    from annotated_types import Le, Lt, MultipleOf

_SUPPORTS_VALIDATE_BY_CONFIG = ConfigDict is not None and {
    "validate_by_alias",
    "validate_by_name",
}.issubset(getattr(ConfigDict, "__annotations__", {}))


class PlainRecord(TypedDict):
    value: int


@dataclass
class PlainDataclass:
    value: int


def test_dataclass_and_typed_dict_work_without_pydantic_import():
    assert isinstance(mock(PlainDataclass, seed=42).value, int)
    assert isinstance(mock(PlainRecord, seed=42)["value"], int)

    code = """
import builtins
original_import = builtins.__import__

def reject_pydantic(name, *args, **kwargs):
    if name == "pydantic" or name.startswith("pydantic."):
        raise AssertionError("smartmock imported Pydantic")
    return original_import(name, *args, **kwargs)

builtins.__import__ = reject_pydantic
from dataclasses import dataclass
from typing import TypedDict
from smartmock import mock

@dataclass
class Record:
    value: int

class TypedRecord(TypedDict):
    value: int

assert isinstance(mock(Record, seed=42).value, int)
assert isinstance(mock(TypedRecord, seed=42)["value"], int)
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


class PydanticV1Like:
    @classmethod
    def parse_obj(cls, values):
        return cls()


class ModelShapedOrdinaryClass:
    model_fields = {}

    @classmethod
    def model_validate(cls, values):
        return cls()


def test_pydantic_v1_style_class_is_not_accepted_as_v2():
    with pytest.raises(TypeError, match="Pydantic v2 BaseModel"):
        mock(PydanticV1Like)


def test_class_with_pydantic_like_attributes_is_not_accepted():
    with pytest.raises(TypeError, match="Pydantic v2 BaseModel"):
        mock(ModelShapedOrdinaryClass)


def test_real_pydantic_v1_model_is_rejected_when_installed():
    try:
        import pydantic
    except ImportError:
        pytest.skip("Pydantic is not installed")

    if not pydantic.__version__.startswith("1."):
        pytest.skip("This check runs only in the isolated Pydantic v1 env")

    class LegacyModel(pydantic.BaseModel):
        value: int

    with pytest.raises(TypeError, match="Pydantic v2 BaseModel"):
        mock(LegacyModel)


pytestmark_pydantic = pytest.mark.skipif(
    BaseModel is None,
    reason="Pydantic is an optional dependency",
)


if BaseModel is not None:

    class SimpleModel(BaseModel):
        identifier: int
        name: str

    class DefaultsModel(BaseModel):
        value: int = 17
        labels: list[str] = PydanticField(default_factory=list)

    class AddressModel(BaseModel):
        city: str

    class NestedModel(BaseModel):
        address: AddressModel
        addresses: list[AddressModel]
        keyed: dict[str, AddressModel]
        pair: tuple[AddressModel, AddressModel]

    class AdditionalTypesModel(BaseModel):
        value: Any
        tags: frozenset[Literal["red", "blue", "green"]] = PydanticField(
            min_length=2,
            max_length=2,
        )

    class OptionalPatternModel(BaseModel):
        value: str | None = PydanticField(
            pattern=r"^item-[a-z]{3}$",
            min_length=8,
            max_length=8,
        )

    class UnionModel(BaseModel):
        maybe: int | None
        choice: int | str

    class Status(Enum):
        READY = "ready"
        PENDING = "pending"

    class SpecialTypesModel(BaseModel):
        status: Status
        amount: Decimal
        created: date
        updated: datetime
        identifier: UUID

    class OptionalModelHolder(BaseModel):
        value: AddressModel | None

    class ModelUnionHolder(BaseModel):
        value: AddressModel | SimpleModel

    class RecursiveModel(BaseModel):
        child: RecursiveModel | None

    class InvalidGeneratedValueModel(BaseModel):
        value: int = PydanticField(gt=1000)

    class NeedsValidatedDataModel(BaseModel):
        source: str = "source"
        derived: str = PydanticField(default_factory=lambda data: data["source"])

    class AliasModel(BaseModel):
        user_name: str = PydanticField(alias="userName")

    class ValidationAliasModel(BaseModel):
        user_name: str = PydanticField(validation_alias="userName")

    class PopulateByNameAliasModel(BaseModel):
        model_config = ConfigDict(populate_by_name=True)
        user_name: str = PydanticField(validation_alias=AliasChoices("userName", "legacyName"))

    class SmartmockFieldModel(BaseModel):
        value: Annotated[int, SmartmockField(min=80, max=80)]

    if _SUPPORTS_VALIDATE_BY_CONFIG:

        class AliasByNameOnlyModel(BaseModel):
            model_config = ConfigDict(
                validate_by_alias=False,
                validate_by_name=True,
            )
            user_name: str = PydanticField(alias="userName")

        class AliasOnlyModel(BaseModel):
            model_config = ConfigDict(
                validate_by_alias=True,
                validate_by_name=False,
            )
            user_name: str = PydanticField(alias="userName")

    class AliasChoicesModel(BaseModel):
        user_name: str = PydanticField(validation_alias=AliasChoices("user_name", "username"))

    class NumericConstraintsModel(BaseModel):
        age: int = PydanticField(ge=21, le=35)
        exclusive: int = PydanticField(gt=10, lt=20)
        multiple: int = PydanticField(
            ge=21,
            le=70,
            multiple_of=7,
        )
        rounded: Annotated[
            int,
            SmartmockField(min=3.1, max=5.9),
        ]
        bounded_float: float = PydanticField(ge=1.1, le=1.1)
        largest_float: float = PydanticField(
            ge=sys.float_info.max,
            le=sys.float_info.max,
        )

    class MultipleConstraintsModel(BaseModel):
        value: float = PydanticField(
            ge=0.1,
            le=1.0,
            multiple_of=0.1,
        )
        negative: int = PydanticField(
            ge=-20,
            le=-10,
            multiple_of=5,
        )

    class ImpossibleNumericRangeModel(BaseModel):
        value: Annotated[
            int,
            PydanticField(gt=10),
            Lt(5),
        ]

    class ImpossibleMultipleModel(BaseModel):
        value: int = PydanticField(
            ge=1,
            le=2,
            multiple_of=3,
        )

    class ImpossibleFloatRangeModel(BaseModel):
        value: float = PydanticField(
            gt=1.0,
            lt=1.0000000000000002,
        )

    class DecimalConstraintsModel(BaseModel):
        exact: Decimal = PydanticField(
            ge=Decimal("123.45"),
            le=Decimal("123.45"),
            multiple_of=Decimal("0.01"),
            max_digits=5,
            decimal_places=2,
        )
        precise: Decimal = PydanticField(
            ge=Decimal("0.1234567890123456789012345678"),
            le=Decimal("0.1234567890123456789012345678"),
            multiple_of=Decimal("0.0000000000000000000000000001"),
            max_digits=28,
            decimal_places=28,
        )

    class DecimalPrecisionModel(BaseModel):
        value: Decimal = PydanticField(
            max_digits=5,
            decimal_places=2,
        )

    class ImpossibleDecimalConstraintsModel(BaseModel):
        value: Decimal = PydanticField(
            ge=Decimal("1000"),
            max_digits=2,
            decimal_places=0,
        )

    class LengthConstraintsModel(BaseModel):
        text: str = PydanticField(min_length=4, max_length=8)
        items: list[int] = PydanticField(min_length=2, max_length=4)
        keys: dict[int, str] = PydanticField(min_length=2, max_length=3)
        tags: set[int] = PydanticField(
            min_length=2,
            max_length=3,
        )
        pair: tuple[int, ...] = PydanticField(
            min_length=2,
            max_length=3,
        )

    class ImpossibleLengthModel(BaseModel):
        value: str = PydanticField(min_length=5, max_length=2)

    class PydanticTwoTupleBoundaryModel(BaseModel):
        value: tuple[int, ...] = PydanticField(
            min_length=2,
            max_length=2,
        )

    class PatternModel(BaseModel):
        code: str = PydanticField(
            pattern=r"^[A-Z]{2}\d{3}$",
            min_length=5,
            max_length=5,
        )

    class UnsupportedPatternModel(BaseModel):
        value: str = PydanticField(pattern=r"\babc\b")

    class PatternLengthConflictModel(BaseModel):
        value: str = PydanticField(
            pattern=r"^a$",
            min_length=2,
        )

    class CombinedMetadataModel(BaseModel):
        value: Annotated[
            int,
            PydanticField(ge=10),
            SmartmockField(min=12, max=12),
            Le(15),
        ]
        multiple: Annotated[
            int,
            PydanticField(gt=2),
            Lt(12),
            MultipleOf(2),
            MultipleOf(3),
        ]

    class PydanticCustomStrategyModel(BaseModel):
        value: int = PydanticField(ge=100, le=100)

    class PydanticNestedConstraintsModel(BaseModel):
        child: DecimalConstraintsModel


@pytestmark_pydantic
def test_generates_simple_model_and_required_fields():
    result = mock(SimpleModel, seed=42)

    assert isinstance(result, SimpleModel)
    assert isinstance(result.identifier, int)
    assert isinstance(result.name, str)


@pytestmark_pydantic
def test_uses_pydantic_defaults_and_default_factory():
    first = mock(DefaultsModel, seed=42)
    second = mock(DefaultsModel, seed=42)

    assert first.value == 17
    assert first.labels == []
    assert first.labels is not second.labels


@pytestmark_pydantic
def test_generates_nested_models_and_supported_collections():
    result = mock(NestedModel, seed=42)

    assert isinstance(result.address, AddressModel)
    assert all(isinstance(item, AddressModel) for item in result.addresses)
    assert all(isinstance(item, AddressModel) for item in result.keyed.values())
    assert all(isinstance(item, AddressModel) for item in result.pair)


@pytestmark_pydantic
def test_generates_any_bytearray_and_frozenset_fields():
    result = mock(AdditionalTypesModel, seed=42)

    assert result.value is None or type(result.value) in (
        bool,
        int,
        float,
        str,
        bytes,
    )
    assert isinstance(result.tags, frozenset)
    assert len(result.tags) == 2
    assert result.tags <= {"red", "blue", "green"}


@pytestmark_pydantic
def test_optional_string_constraints_apply_to_non_none_union_branch():
    values = [mock(OptionalPatternModel, seed=seed).value for seed in range(30)]

    assert any(value is None for value in values)
    assert all(
        value is None
        or (
            value.startswith("item-")
            and len(value) == 8
            and value[5:].islower()
            and value[5:].isalpha()
        )
        for value in values
    )


@pytestmark_pydantic
def test_generates_optional_and_union_fields():
    results = [mock(UnionModel, seed=seed) for seed in range(20)]

    assert all(item.maybe is None or isinstance(item.maybe, int) for item in results)
    assert all(isinstance(item.choice, (int, str)) for item in results)


@pytestmark_pydantic
def test_generates_enum_decimal_date_and_datetime():
    result = mock(SpecialTypesModel, seed=42)

    assert isinstance(result.status, Status)
    assert isinstance(result.amount, Decimal)
    assert isinstance(result.created, date)
    assert isinstance(result.updated, datetime)
    assert isinstance(result.identifier, UUID)


@pytestmark_pydantic
def test_generates_pydantic_models_in_optional_and_union():
    optional_results = [mock(OptionalModelHolder, seed=seed).value for seed in range(30)]
    union_results = [mock(ModelUnionHolder, seed=seed).value for seed in range(10)]

    assert any(value is None for value in optional_results)
    assert any(isinstance(value, AddressModel) for value in optional_results)
    assert all(isinstance(value, (AddressModel, SimpleModel)) for value in union_results)


@pytestmark_pydantic
def test_local_model_forward_references_use_field_info_annotations():
    class LocalAddress(BaseModel):
        city: str

    class LocalUser(BaseModel):
        address: LocalAddress

    result = mock(LocalUser, seed=42)

    assert isinstance(result.address, LocalAddress)


@pytestmark_pydantic
def test_unresolved_pydantic_forward_reference_has_field_context():
    class UnresolvedModel(BaseModel):
        value: "PydanticTypeThatDoesNotExist"  # noqa: F821

    with pytest.raises(
        ValueError,
        match="UnresolvedModel.*value.*Unable to resolve",
    ):
        mock(UnresolvedModel, seed=42)


@pytestmark_pydantic
def test_seeded_generation_is_reproducible():
    assert mock(SimpleModel, seed=42) == mock(SimpleModel, seed=42)


@pytestmark_pydantic
def test_batch_generation_uses_the_existing_rng_contract():
    result = mock(SimpleModel, count=4, seed=42)
    repeated = mock(SimpleModel, count=4, seed=42)

    assert len(result) == 4
    assert all(isinstance(item, SimpleModel) for item in result)
    assert result == repeated


@pytestmark_pydantic
def test_custom_strategies_are_used_for_model_fields():
    class CustomNameStrategy(Strategy):
        def generate(self, rng=None):
            return "custom"

    StrategyResolver.register(
        str,
        CustomNameStrategy,
        field_name="name",
    )

    try:
        result = mock(SimpleModel, seed=42)
    finally:
        StrategyResolver.unregister(str, field_name="name")

    assert result.name == "custom"


@pytestmark_pydantic
def test_custom_strategy_can_replace_nested_pydantic_generation():
    class AddressHolder(BaseModel):
        address: AddressModel

    class CustomAddressStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return AddressModel(city="strategy")

    StrategyResolver.register(AddressModel, CustomAddressStrategy)

    try:
        customized = mock(AddressHolder, seed=42)
    finally:
        assert StrategyResolver.unregister(AddressModel)

    generated_after_unregister = mock(AddressHolder, seed=42)

    assert customized.address == AddressModel(city="strategy")
    assert CustomAddressStrategy.calls == 1
    assert isinstance(generated_after_unregister.address, AddressModel)
    assert generated_after_unregister.address != customized.address


@pytestmark_pydantic
def test_recursive_model_respects_the_nesting_limit():
    class AlwaysRecurseRng:
        def random(self):
            return 0.99

        def choice(self, sequence):
            return sequence[0]

    with pytest.raises(
        ValueError,
        match="Maximum Pydantic model nesting depth",
    ):
        mock(RecursiveModel, _rng=AlwaysRecurseRng())


@pytestmark_pydantic
def test_validation_error_contains_model_and_field_context():
    class CountingStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return 7

    StrategyResolver.register(
        int,
        CountingStrategy,
        field_name="value",
    )
    with pytest.raises(
        ValueError,
        match="InvalidGeneratedValueModel.*value",
    ) as error:
        try:
            mock(InvalidGeneratedValueModel, seed=42)
        finally:
            StrategyResolver.unregister(int, field_name="value")

    assert CountingStrategy.calls == 1
    from pydantic import ValidationError

    assert isinstance(error.value.__cause__, ValidationError)


@pytestmark_pydantic
def test_string_alias_is_used_for_validation():
    result = mock(AliasModel, seed=42)

    assert isinstance(result.user_name, str)


@pytestmark_pydantic
def test_string_validation_alias_is_used_for_validation():
    result = mock(ValidationAliasModel, seed=42)

    assert isinstance(result.user_name, str)


@pytestmark_pydantic
def test_populate_by_name_allows_a_complex_alias_to_use_field_name():
    result = mock(PopulateByNameAliasModel, seed=42)

    assert isinstance(result.user_name, str)


@pytest.mark.skipif(
    not _SUPPORTS_VALIDATE_BY_CONFIG,
    reason=(
        "validate_by_alias/validate_by_name were added in Pydantic 2.11; "
        "older v2 versions use populate_by_name"
    ),
)
def test_validate_by_alias_false_and_validate_by_name_true():
    result = mock(AliasByNameOnlyModel, seed=42)

    assert isinstance(result.user_name, str)


@pytest.mark.skipif(
    not _SUPPORTS_VALIDATE_BY_CONFIG,
    reason=(
        "validate_by_alias/validate_by_name were added in Pydantic 2.11; "
        "older v2 versions use populate_by_name"
    ),
)
def test_validate_by_alias_true_and_validate_by_name_false():
    result = mock(AliasOnlyModel, seed=42)

    assert isinstance(result.user_name, str)


@pytestmark_pydantic
def test_smartmock_field_metadata_remains_available_in_annotated():
    result = mock(SmartmockFieldModel, seed=42)

    assert result.value == 80


@pytestmark_pydantic
def test_unsupported_alias_has_a_clear_error():
    with pytest.raises(
        ValueError,
        match="AliasChoicesModel.*unsupported validation alias",
    ):
        mock(AliasChoicesModel, seed=42)


@pytestmark_pydantic
def test_default_factory_requiring_validated_data_is_not_called():
    with pytest.raises(
        ValueError,
        match="NeedsValidatedDataModel.*derived.*validated data",
    ):
        mock(NeedsValidatedDataModel, seed=42)


@pytestmark_pydantic
def test_pydantic_model_uses_faker_for_supported_string_field():
    pytest.importorskip("faker")

    class FakerModel(BaseModel):
        name: str

    result = mock(FakerModel, seed=42, use_faker=True)

    assert isinstance(result.name, str)
    assert " " in result.name


@pytestmark_pydantic
def test_generates_inclusive_exclusive_and_multiple_numeric_constraints():
    result = mock(NumericConstraintsModel, seed=42)

    assert 21 <= result.age <= 35
    assert 10 < result.exclusive < 20
    assert 21 <= result.multiple <= 70
    assert result.multiple % 7 == 0
    assert result.rounded in (4, 5)
    assert result.bounded_float == 1.1
    assert result.largest_float == sys.float_info.max


@pytestmark_pydantic
def test_float_and_negative_integer_multiple_of_constraints():
    for seed in range(20):
        result = mock(MultipleConstraintsModel, seed=seed)
        assert 0.1 <= result.value <= 1.0
        assert abs(result.value / 0.1 - round(result.value / 0.1)) < 1e-8
        assert -20 <= result.negative <= -10
        assert result.negative % 5 == 0


@pytestmark_pydantic
def test_impossible_numeric_constraints_fail_before_model_validation():
    for model in (
        ImpossibleNumericRangeModel,
        ImpossibleMultipleModel,
        ImpossibleFloatRangeModel,
        ImpossibleDecimalConstraintsModel,
    ):
        with pytest.raises(ValueError) as error:
            mock(model, seed=42)

        assert error.value.__cause__ is None


@pytestmark_pydantic
def test_decimal_constraints_preserve_exact_precision():
    result = mock(DecimalConstraintsModel, seed=42)

    assert result.exact == Decimal("123.45")
    assert result.exact % Decimal("0.01") == 0
    assert result.precise == Decimal("0.1234567890123456789012345678")

    for seed in range(20):
        value = mock(DecimalPrecisionModel, seed=seed).value
        assert isinstance(value, Decimal)
        assert len(value.as_tuple().digits) <= 5
        assert max(0, -value.as_tuple().exponent) <= 2


@pytestmark_pydantic
def test_length_constraints_cover_strings_and_supported_collections():
    result = mock(LengthConstraintsModel, seed=42)

    assert 4 <= len(result.text) <= 8
    assert 2 <= len(result.items) <= 4
    assert 2 <= len(result.keys) <= 3
    assert 2 <= len(result.tags) <= 3
    assert 2 <= len(result.pair) <= 3


@pytestmark_pydantic
def test_impossible_length_constraints_fail_before_model_validation():
    with pytest.raises(ValueError, match="min_length"):
        mock(ImpossibleLengthModel, seed=42)


@pytestmark_pydantic
def test_pydantic_20_tuple_max_length_boundary_is_reported():
    import pydantic

    if pydantic.__version__.split(".")[:2] == ["2", "0"]:
        with pytest.raises(
            ValueError,
            match="Pydantic 2.0 tuple max_length",
        ):
            mock(PydanticTwoTupleBoundaryModel, seed=42)
    else:
        result = mock(PydanticTwoTupleBoundaryModel, seed=42)
        assert len(result.value) == 2


@pytestmark_pydantic
def test_pattern_generation_matches_supported_regular_expressions():
    import re

    for seed in range(20):
        result = mock(PatternModel, seed=seed)
        assert re.fullmatch(r"[A-Z]{2}\d{3}", result.code)
        assert len(result.code) == 5


@pytestmark_pydantic
def test_unsupported_patterns_fail_with_a_clear_error():
    with pytest.raises(ValueError, match="unsupported regex construct"):
        mock(UnsupportedPatternModel, seed=42)


@pytestmark_pydantic
def test_pattern_and_length_conflicts_are_reported():
    with pytest.raises(ValueError, match="pattern.*length"):
        mock(PatternLengthConflictModel, seed=42)


@pytestmark_pydantic
def test_annotated_metadata_combines_pydantic_and_smartmock_fields():
    for seed in range(20):
        result = mock(CombinedMetadataModel, seed=seed)
        assert result.value == 12
        assert 2 < result.multiple < 12
        assert result.multiple % 6 == 0


@pytestmark_pydantic
def test_custom_strategy_takes_precedence_over_pydantic_constraints():
    class InvalidValueStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return 7

    StrategyResolver.register(
        int,
        InvalidValueStrategy,
        field_name="value",
    )
    try:
        with pytest.raises(ValueError) as error:
            mock(PydanticCustomStrategyModel, seed=42)
    finally:
        StrategyResolver.unregister(int, field_name="value")

    assert InvalidValueStrategy.calls == 1
    assert error.value.__cause__ is not None
    assert "PydanticCustomStrategyModel" in str(error.value)


@pytestmark_pydantic
def test_constraints_preserve_seed_batch_and_nested_generation():
    first = mock(PydanticNestedConstraintsModel, count=3, seed=42)
    second = mock(PydanticNestedConstraintsModel, count=3, seed=42)

    assert first == second
    assert all(item.child.exact == Decimal("123.45") for item in first)


@pytestmark_pydantic
def test_pydantic_constraints_do_not_regress_dataclass_or_typed_dict():
    @dataclass
    class ConstrainedDataclass:
        value: int = SmartmockField(min=25, max=25)

    class ConstrainedTypedDict(TypedDict):
        value: int

    assert mock(ConstrainedDataclass, seed=42).value == 25
    assert isinstance(mock(ConstrainedTypedDict, seed=42)["value"], int)


def _is_pydantic_20():
    import pydantic

    return pydantic.__version__.split(".")[:2] == ["2", "0"]


def _constrained_model(annotation, **field_kwargs):
    namespace = {"__annotations__": {"value": annotation}}
    if field_kwargs:
        namespace["value"] = PydanticField(**field_kwargs)
    return type("ConstrainedModel", (BaseModel,), namespace)


def _decimal_parts(value):
    _, digits, exponent = value.as_tuple()
    significant = list(digits)
    while len(significant) > 1 and significant[-1] == 0:
        significant.pop()
        exponent += 1
    if not any(significant):
        return 0, 0, 0
    fractional = max(0, -exponent)
    whole = max(0, len(significant) + exponent)
    return whole + fractional, whole, fractional


# Numeric constraint tests


@pytestmark_pydantic
def test_numeric_inclusive_exclusive_and_boundary_constraints():
    class Model(BaseModel):
        inclusive: int = PydanticField(ge=-5, le=-5)
        exclusive: int = PydanticField(gt=-6, lt=-4)
        mixed: int = PydanticField(ge=-10, gt=-10, le=-5, lt=-4)
        low_float: float = PydanticField(ge=-1.5, le=-1.5)
        largest: float = PydanticField(
            ge=sys.float_info.max,
            le=sys.float_info.max,
        )
        subnormal: float = PydanticField(ge=5e-324, le=5e-324)
        normal_min: float = PydanticField(
            ge=sys.float_info.min,
            le=sys.float_info.min,
        )

    for seed in range(10):
        result = mock(Model, seed=seed)
        assert result.inclusive == -5
        assert result.exclusive == -5
        assert -9 <= result.mixed <= -5
        assert result.low_float == -1.5
        assert result.largest == sys.float_info.max
        assert result.subnormal == 5e-324
        assert result.normal_min == sys.float_info.min


@pytestmark_pydantic
def test_negative_numeric_and_multiple_constraints():
    class Model(BaseModel):
        negative: int = PydanticField(
            ge=-30,
            le=-10,
            multiple_of=5,
        )
        multiple: float = PydanticField(
            ge=-2.0,
            le=2.0,
            multiple_of=0.25,
        )
        combined_multiple: int = PydanticField(
            ge=-20,
            le=20,
            multiple_of=6,
        )

    for seed in range(20):
        result = mock(Model, seed=seed)
        assert -30 <= result.negative <= -10
        assert result.negative % 5 == 0
        assert -2.0 <= result.multiple <= 2.0
        assert abs(result.multiple / 0.25 - round(result.multiple / 0.25)) < 1e-8
        assert -20 <= result.combined_multiple <= 20
        assert result.combined_multiple % 6 == 0


@pytestmark_pydantic
def test_multiple_numeric_metadata_constraints_intersect():
    from annotated_types import Ge, Gt, Le, Lt, MultipleOf

    model = _constrained_model(
        Annotated[
            int,
            Ge(10),
            Le(30),
            Gt(10),
            Lt(30),
            MultipleOf(2),
            MultipleOf(3),
        ]
    )

    for seed in range(20):
        value = mock(model, seed=seed).value
        assert 10 < value < 30
        assert value % 6 == 0


@pytestmark_pydantic
def test_impossible_numeric_constraints_report_clear_errors():
    class ImpossibleIntModel(BaseModel):
        value: int = PydanticField(ge=10, le=5)

    class ImpossibleMultipleModel(BaseModel):
        value: int = PydanticField(ge=1, le=2, multiple_of=3)

    class ImpossibleFloatModel(BaseModel):
        value: float = PydanticField(
            ge=1.0000000000000002,
            le=1.0,
        )

    class ImpossibleDecimalModel(BaseModel):
        value: Decimal = PydanticField(
            ge=Decimal("1.01"),
            le=Decimal("1.00"),
        )

    for model in (
        ImpossibleIntModel,
        ImpossibleMultipleModel,
        ImpossibleFloatModel,
        ImpossibleDecimalModel,
    ):
        with pytest.raises(ValueError) as error:
            mock(model, seed=42)
        assert error.value.__cause__ is None


@pytestmark_pydantic
def test_non_finite_bounds_are_handled_explicitly():
    class InfiniteBoundsModel(BaseModel):
        lower: float = PydanticField(ge=float("-inf"))
        upper: float = PydanticField(le=float("inf"))
        both: float = PydanticField(
            gt=float("-inf"),
            lt=float("inf"),
        )
        decimal_lower: Decimal = PydanticField(ge=Decimal("-Infinity"))
        decimal_upper: Decimal = PydanticField(le=Decimal("Infinity"))

    for seed in range(5):
        result = mock(InfiniteBoundsModel, seed=seed)
        assert all(abs(getattr(result, name)) < float("inf") for name in ("lower", "upper", "both"))
        assert result.decimal_lower.is_finite()
        assert result.decimal_upper.is_finite()

    nan_model = _constrained_model(float, ge=float("nan"))
    with pytest.raises(ValueError, match="non-finite ge constraint"):
        mock(nan_model, seed=1)

    decimal_nan = _constrained_model(Decimal, ge=Decimal("NaN"))
    with pytest.raises(ValueError, match="non-finite ge constraint"):
        mock(decimal_nan, seed=1)

    for field_kwargs in (
        {"ge": float("inf")},
        {"gt": float("inf")},
        {"le": float("-inf")},
        {"lt": float("-inf")},
    ):
        model = _constrained_model(float, **field_kwargs)
        with pytest.raises(
            ValueError,
            match="require a non-finite value",
        ) as error:
            mock(model, seed=1)
        assert error.value.__cause__ is None

    decimal_inf = _constrained_model(
        Decimal,
        ge=Decimal("Infinity"),
    )
    with pytest.raises(ValueError, match="require a non-finite value"):
        mock(decimal_inf, seed=1)


@pytestmark_pydantic
def test_float_multiple_of_boundary_and_multiple_constraints():
    class BoundaryModel(BaseModel):
        equal: float = PydanticField(
            ge=0.3,
            le=0.3,
            multiple_of=0.1,
        )
        strict: float = PydanticField(
            gt=0.2,
            lt=0.4,
            multiple_of=0.1,
        )
        tenths: float = PydanticField(
            ge=0.0,
            le=1.0,
            multiple_of=0.1,
            # A second MultipleOf is added through metadata below.
        )

    class CombinedModel(BaseModel):
        value: float = PydanticField(
            ge=0.0,
            le=1.2,
            multiple_of=0.2,
        )

    assert mock(BoundaryModel, seed=3).equal == 0.3
    assert mock(BoundaryModel, seed=3).strict == 0.3
    for seed in range(20):
        result = mock(BoundaryModel, seed=seed)
        assert 0.0 <= result.tenths <= 1.0
        assert abs(result.tenths / 0.1 - round(result.tenths / 0.1)) < 1e-8
        combined = mock(CombinedModel, seed=seed).value
        assert 0.0 <= combined <= 1.2
        assert abs(combined / 0.2 - round(combined / 0.2)) < 1e-8


@pytestmark_pydantic
def test_float_multiple_of_metadata_intersection():
    from annotated_types import Ge, Le, MultipleOf

    model = _constrained_model(
        Annotated[
            float,
            Ge(0.0),
            Le(1.2),
            MultipleOf(0.3),
        ],
        multiple_of=0.2,
    )
    # Annotation metadata and Field keyword constraints both contribute.
    for seed in range(20):
        value = mock(model, seed=seed).value
        assert 0.0 <= value <= 1.2
        assert abs(value / 0.2 - round(value / 0.2)) < 1e-8
        assert abs(value / 0.3 - round(value / 0.3)) < 1e-8


# Decimal constraint tests


@pytestmark_pydantic
def test_decimal_precision_combinations_are_validated():
    class Model(BaseModel):
        precise: Decimal = PydanticField(
            max_digits=5,
            decimal_places=2,
        )
        digits_only: Decimal = PydanticField(max_digits=3)
        places_only: Decimal = PydanticField(decimal_places=3)
        tight: Decimal = PydanticField(
            max_digits=4,
            decimal_places=2,
            ge=Decimal("-99.99"),
            le=Decimal("99.99"),
        )

    for seed in range(30):
        result = mock(Model, seed=seed)

        total, whole, fractional = _decimal_parts(result.precise)
        assert total <= 5
        assert fractional <= 2
        assert whole <= 3

        total, _, _ = _decimal_parts(result.digits_only)
        assert total <= 3

        _, _, fractional = _decimal_parts(result.places_only)
        assert fractional <= 3

        assert Decimal("-99.99") <= result.tight <= Decimal("99.99")
        total, whole, fractional = _decimal_parts(result.tight)
        assert total <= 4
        assert whole <= 2
        assert fractional <= 2


@pytestmark_pydantic
def test_decimal_bounds_multiple_and_precision_together():
    class Model(BaseModel):
        exact: Decimal = PydanticField(
            ge=Decimal("-2.50"),
            le=Decimal("-2.50"),
            multiple_of=Decimal("0.01"),
            max_digits=3,
            decimal_places=2,
        )
        range_value: Decimal = PydanticField(
            gt=Decimal("0.10"),
            lt=Decimal("0.90"),
            multiple_of=Decimal("0.05"),
            max_digits=3,
            decimal_places=2,
        )
        multiple_pair: Decimal = PydanticField(
            ge=Decimal("-1.00"),
            le=Decimal("1.00"),
            multiple_of=Decimal("0.10"),
        )

    for seed in range(20):
        result = mock(Model, seed=seed)
        assert result.exact == Decimal("-2.50")
        assert Decimal("0.10") < result.range_value < Decimal("0.90")
        assert result.range_value % Decimal("0.05") == 0
        assert Decimal("-1.00") <= result.multiple_pair <= Decimal("1.00")
        assert result.multiple_pair % Decimal("0.10") == 0


@pytestmark_pydantic
def test_decimal_zero_and_invalid_precision_edges():
    zero_digits = _constrained_model(
        Decimal,
        max_digits=0,
    )
    with pytest.raises(
        ValueError,
        match="max_digits=0",
    ) as error:
        mock(zero_digits, seed=1)
    assert error.value.__cause__ is None

    equal_precision = _constrained_model(
        Decimal,
        max_digits=2,
        decimal_places=2,
    )
    for seed in range(20):
        value = mock(equal_precision, seed=seed).value
        assert isinstance(value, Decimal)

    inverted_precision = _constrained_model(
        Decimal,
        max_digits=2,
        decimal_places=3,
    )
    if _is_pydantic_20():
        with pytest.raises(
            ValueError,
            match="decimal_places greater than max_digits",
        ) as error:
            mock(inverted_precision, seed=1)
        assert error.value.__cause__ is None
    else:
        for seed in range(10):
            value = mock(inverted_precision, seed=seed).value
            total, whole, fractional = _decimal_parts(value)
            assert total <= 2
            assert whole == 0
            assert fractional <= 3


@pytestmark_pydantic
def test_decimal_float_bounds_and_multiple_compatibility():
    bounds_model = _constrained_model(
        Decimal,
        ge=0.1,
        le=0.3,
    )
    for seed in range(20):
        value = mock(bounds_model, seed=seed).value
        assert Decimal("0.1") <= value <= Decimal("0.3")

    exact_model = _constrained_model(
        Decimal,
        ge=0.1,
        le=0.1,
    )
    for seed in range(3):
        assert isinstance(mock(exact_model, seed=seed).value, Decimal)

    multiple_model = _constrained_model(
        Decimal,
        ge=0,
        le=1,
        multiple_of=0.1,
    )
    if _is_pydantic_20():
        with pytest.raises(
            ValueError,
            match="float multiple_of for Decimal",
        ) as error:
            mock(multiple_model, seed=1)
        assert error.value.__cause__ is None
    else:
        for seed in range(20):
            value = mock(multiple_model, seed=seed).value
            assert Decimal("0") <= value <= Decimal("1")
            assert value % Decimal("0.1") == 0


@pytestmark_pydantic
def test_decimal_large_precision_limits_stay_bounded():
    model = _constrained_model(
        Decimal,
        max_digits=10**9,
        decimal_places=2,
        ge=Decimal("-10"),
        le=Decimal("10"),
    )

    for seed in range(10):
        value = mock(model, seed=seed).value
        total, whole, fractional = _decimal_parts(value)
        assert total <= 10**9
        assert whole <= 2
        assert fractional <= 2


# Length constraint tests


@pytestmark_pydantic
def test_length_constraints_include_zero_length_bounds():
    class Model(BaseModel):
        text: str = PydanticField(max_length=0)
        items: list[int] = PydanticField(max_length=0)
        mapping: dict[str, int] = PydanticField(max_length=0)
        tags: set[int] = PydanticField(max_length=0)
        exact: str = PydanticField(min_length=3, max_length=3)

    result = mock(Model, seed=7)
    assert result.text == ""
    assert result.items == []
    assert result.mapping == {}
    assert result.tags == set()
    assert len(result.exact) == 3

    pair_model = _constrained_model(tuple[int, ...], max_length=0)
    if _is_pydantic_20():
        with pytest.raises(
            ValueError,
            match="Pydantic 2.0 tuple max_length",
        ) as error:
            mock(pair_model, seed=7)
        assert error.value.__cause__ is None
    else:
        assert mock(pair_model, seed=7).value == ()


@pytestmark_pydantic
def test_collection_length_constraints_preserve_cardinality():
    class Model(BaseModel):
        items: list[int] = PydanticField(min_length=3, max_length=3)
        mapping: dict[str, int] = PydanticField(
            min_length=2,
            max_length=2,
        )
        tags: set[int] = PydanticField(min_length=2, max_length=2)
        pair: tuple[int, ...] = PydanticField(
            min_length=3,
            max_length=4,
        )

    for seed in range(20):
        result = mock(Model, seed=seed)
        assert len(result.items) == 3
        assert len(result.mapping) == 2
        assert len(result.tags) == 2
        if _is_pydantic_20():
            # Pydantic 2.0 rejects len == max_length, so only 3 is possible.
            assert len(result.pair) == 3
        else:
            assert 3 <= len(result.pair) <= 4


@pytestmark_pydantic
def test_min_length_exceeding_finite_cardinality_fails_early():
    class Status(Enum):
        FIRST = "first"
        SECOND = "second"

    cases = [
        _constrained_model(set[bool], min_length=3),
        _constrained_model(
            set[Annotated[int, PydanticField(ge=1, le=3)]],
            min_length=4,
        ),
        _constrained_model(set[Status], min_length=3),
        _constrained_model(dict[bool, int], min_length=3),
        _constrained_model(
            dict[Annotated[int, PydanticField(ge=1, le=3)], int],
            min_length=4,
        ),
    ]

    for model in cases:
        with pytest.raises(ValueError, match="finite cardinality") as error:
            mock(model, seed=1)
        assert error.value.__cause__ is None


@pytestmark_pydantic
def test_impossible_length_and_fixed_tuple_constraints_fail_early():
    impossible = _constrained_model(str, min_length=5, max_length=2)
    with pytest.raises(ValueError, match="min_length") as error:
        mock(impossible, seed=1)
    assert error.value.__cause__ is None

    short_tuple = _constrained_model(tuple[int, int], max_length=1)
    with pytest.raises(ValueError, match="Tuple length") as error:
        mock(short_tuple, seed=1)
    assert error.value.__cause__ is None

    long_tuple = _constrained_model(tuple[int, int], min_length=3)
    with pytest.raises(ValueError, match="Tuple length") as error:
        mock(long_tuple, seed=1)
    assert error.value.__cause__ is None


@pytestmark_pydantic
def test_nested_collection_constraints_are_applied_to_elements():
    class Model(BaseModel):
        names: list[Annotated[str, PydanticField(min_length=2, max_length=2)]]
        scores: dict[
            str,
            Annotated[int, PydanticField(ge=5, le=5)],
        ]
        pairs: tuple[
            Annotated[int, PydanticField(ge=7, le=7)],
            ...,
        ]
        nested: list[list[Annotated[int, PydanticField(ge=-2, le=-2)]]]

    for seed in range(10):
        result = mock(Model, seed=seed)
        assert all(len(name) == 2 for name in result.names)
        assert all(score == 5 for score in result.scores.values())
        assert all(pair == 7 for pair in result.pairs)
        assert all(item == -2 for row in result.nested for item in row)


@pytestmark_pydantic
def test_nested_collection_lengths_apply_at_each_depth():
    class Model(BaseModel):
        matrix: list[
            Annotated[
                list[Annotated[int, PydanticField(ge=1, le=2)]],
                PydanticField(min_length=2, max_length=2),
            ]
        ] = PydanticField(min_length=1, max_length=1)
        keyed: dict[
            Annotated[str, PydanticField(min_length=2, max_length=2)],
            Annotated[str, PydanticField(min_length=3, max_length=3)],
        ] = PydanticField(min_length=2, max_length=2)

    for seed in range(15):
        result = mock(Model, seed=seed)
        assert len(result.matrix) == 1
        assert len(result.matrix[0]) == 2
        assert all(1 <= item <= 2 for item in result.matrix[0])
        assert len(result.keyed) == 2
        assert all(len(key) == 2 for key in result.keyed)
        assert all(len(value) == 3 for value in result.keyed.values())


@pytestmark_pydantic
def test_int_constraints_round_fractional_bounds_and_strict_edges():
    class Model(BaseModel):
        rounded: Annotated[
            int,
            SmartmockField(min=-4.9, max=-2.1),
        ] = PydanticField(ge=-5, lt=-1)
        strict_edges: int = PydanticField(ge=5, gt=5, le=7, lt=7)

    for seed in range(15):
        result = mock(Model, seed=seed)
        assert result.rounded in (-4, -3)
        assert result.strict_edges == 6


@pytestmark_pydantic
def test_float_strict_and_adjacent_representable_boundaries():
    adjacent = math.nextafter(1.0, 2.0)
    upper_adjacent = math.nextafter(adjacent, 2.0)

    class Model(BaseModel):
        exact_adjacent: float = PydanticField(
            ge=adjacent,
            le=adjacent,
        )
        open_adjacent: float = PydanticField(
            gt=1.0,
            lt=upper_adjacent,
        )
        strict_int: int = PydanticField(strict=True, ge=1, le=3)
        strict_float: float = PydanticField(
            strict=True,
            ge=1.0,
            le=3.0,
        )

    for seed in range(10):
        result = mock(Model, seed=seed)
        assert result.exact_adjacent == adjacent
        assert result.open_adjacent == adjacent
        assert type(result.strict_int) is int
        assert 1 <= result.strict_int <= 3
        assert type(result.strict_float) is float
        assert 1.0 <= result.strict_float <= 3.0


@pytestmark_pydantic
def test_negative_float_multiple_of_and_crossing_ranges():
    negative = _constrained_model(
        float,
        ge=-1.0,
        le=-0.2,
        multiple_of=0.1,
    )
    crossing = _constrained_model(
        float,
        ge=-0.5,
        le=0.5,
        multiple_of=0.1,
    )

    if _is_pydantic_20():
        with pytest.raises(
            ValueError,
            match="Pydantic 2.0 rejects negative float multiple_of",
        ) as error:
            mock(negative, seed=1)
        assert error.value.__cause__ is None
        for seed in range(10):
            value = mock(crossing, seed=seed).value
            assert 0.0 <= value <= 0.5
            assert abs(value / 0.1 - round(value / 0.1)) < 1e-8
    else:
        for seed in range(10):
            negative_value = mock(negative, seed=seed).value
            assert -1.0 <= negative_value <= -0.2
            assert abs(negative_value / 0.1 - round(negative_value / 0.1)) < 1e-8
            crossing_value = mock(crossing, seed=seed).value
            assert -0.5 <= crossing_value <= 0.5


@pytestmark_pydantic
def test_decimal_negative_fractional_trailing_zero_and_zero_precision():
    class Model(BaseModel):
        small_negative: Decimal = PydanticField(
            ge=Decimal("-0.05"),
            le=Decimal("-0.01"),
            multiple_of=Decimal("0.01"),
            max_digits=2,
            decimal_places=2,
        )
        trailing: Decimal = PydanticField(
            ge=Decimal("1.2300"),
            le=Decimal("1.2300"),
            max_digits=6,
            decimal_places=4,
        )

    for seed in range(15):
        result = mock(Model, seed=seed)
        assert Decimal("-0.05") <= result.small_negative <= Decimal("-0.01")
        assert result.small_negative % Decimal("0.01") == 0
        total, whole, fractional = _decimal_parts(result.small_negative)
        assert total <= 2
        assert whole == 0
        assert fractional <= 2
        assert result.trailing == Decimal("1.23")
        total, whole, fractional = _decimal_parts(result.trailing)
        assert total <= 6
        assert whole <= 2
        assert fractional <= 4

    zero_precision = _constrained_model(
        Decimal,
        max_digits=2,
        decimal_places=2,
        ge=Decimal("0"),
        le=Decimal("0"),
    )
    if _is_pydantic_20():
        with pytest.raises(
            ValueError,
            match="no Decimal satisfies",
        ) as error:
            mock(zero_precision, seed=1)
        assert error.value.__cause__ is None
    else:
        for seed in range(5):
            assert mock(zero_precision, seed=seed).value == Decimal("0")


@pytestmark_pydantic
def test_decimal_multiple_metadata_and_impossible_precision_conflicts():
    model = _constrained_model(
        Annotated[
            Decimal,
            PydanticField(
                ge=Decimal("-1"),
                le=Decimal("1"),
                multiple_of=Decimal("0.1"),
            ),
            MultipleOf(Decimal("0.25")),
        ]
    )
    for seed in range(15):
        value = mock(model, seed=seed).value
        assert Decimal("-1") <= value <= Decimal("1")
        assert value % Decimal("0.1") == 0
        assert value % Decimal("0.25") == 0

    impossible_whole = _constrained_model(
        Decimal,
        max_digits=3,
        decimal_places=2,
        ge=Decimal("10"),
        le=Decimal("20"),
    )
    with pytest.raises(ValueError, match="no Decimal satisfies") as error:
        mock(impossible_whole, seed=1)
    assert error.value.__cause__ is None

    impossible_places = _constrained_model(
        Decimal,
        decimal_places=2,
        ge=Decimal("0.001"),
        le=Decimal("0.009"),
    )
    with pytest.raises(ValueError, match="no Decimal satisfies") as error:
        mock(impossible_places, seed=1)
    assert error.value.__cause__ is None


@pytestmark_pydantic
def test_annotated_nested_metadata_in_optional_union_and_wrappers():
    class Model(BaseModel):
        optional_value: Annotated[
            int | None,
            PydanticField(ge=5, le=7),
        ]
        union_value: Annotated[
            int | float,
            PydanticField(ge=5, le=7),
        ]
        wrapped: Annotated[
            int,
            PydanticField(ge=10),
            Annotated[int, PydanticField(le=20)],
        ]

    for seed in range(30):
        result = mock(Model, seed=seed)
        assert result.optional_value is None or 5 <= result.optional_value <= 7
        assert 5 <= result.union_value <= 7
        assert 10 <= result.wrapped <= 20


@pytestmark_pydantic
def test_pattern_generation_supports_groups_classes_and_quantifiers():
    import re

    class Model(BaseModel):
        code: str = PydanticField(
            pattern=r"(?:AB|CD)[a-z]{2}\d{1,3}",
        )
        slug: str = PydanticField(
            pattern=r"^[a-z]+(?:-[a-z]+)*$",
        )
        hex_color: str = PydanticField(
            pattern=r"^#[0-9a-fA-F]{6}$",
        )
        cyrillic: str = PydanticField(
            pattern=r"^[\u0410-\u042f\u0401]{2}$",
        )
        bounded: str = PydanticField(
            pattern=r"^[a-z]+$",
            min_length=3,
            max_length=5,
        )

    first = mock(Model, seed=17)
    repeated = mock(Model, seed=17)
    assert first == repeated

    for seed in range(25):
        result = mock(Model, seed=seed)
        assert re.fullmatch(r"(?:AB|CD)[a-z]{2}\d{1,3}", result.code)
        assert re.fullmatch(r"[a-z]+(?:-[a-z]+)*", result.slug)
        assert re.fullmatch(r"#[0-9a-fA-F]{6}", result.hex_color)
        assert re.fullmatch(
            r"[\u0410-\u042f\u0401]{2}",
            result.cyrillic,
        )
        assert 3 <= len(result.bounded) <= 5
        assert result.bounded.isalpha()


@pytestmark_pydantic
@pytest.mark.parametrize(
    "pattern",
    [
        r"\babc\b",
        r"^a+?$",
        r"(?i)abc",
        r"[a~~b]",
        r"(?P<named>a)",
    ],
)
def test_pattern_rejects_unsupported_constructs_without_ignoring_them(
    pattern,
):
    model = _constrained_model(str, pattern=pattern)
    with pytest.raises(
        ValueError,
        match="unsupported regex construct",
    ) as error:
        mock(model, seed=1)
    assert error.value.__cause__ is not None


def test_pattern_parser_and_generator_guard_unsafe_inputs():
    import random

    from smartmock._patterns import generate_pattern

    cases = [
        (r"a{,3}", {}, "repetition without a lower bound"),
        (r"a{10001}", {}, "repetition count exceeds safe limit"),
        (r"a{1001}", {}, "pattern minimum length exceeds safe limit"),
        (
            r"a*",
            {"min_length": 1001},
            "pattern minimum length exceeds safe limit",
        ),
        (r"[a&&b]", {}, "character class set operations"),
        (r"^a+?$", {}, "lazy and possessive quantifiers"),
    ]
    for pattern, kwargs, message in cases:
        with pytest.raises(ValueError, match=message):
            generate_pattern(pattern, random.Random(1), **kwargs)


@pytestmark_pydantic
def test_pattern_with_huge_declared_max_length_stays_bounded():
    model = _constrained_model(
        str,
        pattern=r"^a*$",
        max_length=10**9,
    )
    value = mock(model, seed=1).value
    assert len(value) <= 1000
    assert set(value) <= {"a"}


@pytestmark_pydantic
def test_explicit_smartmock_fields_override_constraints_and_conflicts_fail():
    class CompatibleModel(BaseModel):
        value: Annotated[
            int,
            SmartmockField(max=5),
        ] = PydanticField(ge=1, le=10)

    for seed in range(10):
        assert 1 <= mock(CompatibleModel, seed=seed).value <= 5

    class ConflictingIntModel(BaseModel):
        value: Annotated[
            int,
            SmartmockField(min=5, max=5),
        ] = PydanticField(gt=10)

    class ConflictingAnnotatedModel(BaseModel):
        value: Annotated[
            int,
            PydanticField(ge=10),
            SmartmockField(min=5, max=5),
        ]

    class ConflictingDefaultModel(BaseModel):
        value: Annotated[
            str,
            SmartmockField(default="abc"),
        ] = PydanticField(min_length=5)

    for model in (
        ConflictingIntModel,
        ConflictingAnnotatedModel,
        ConflictingDefaultModel,
    ):
        with pytest.raises(
            ValueError,
            match="Generated values failed validation",
        ) as error:
            mock(model, seed=42)
        assert error.value.__cause__ is not None
        assert type(error.value.__cause__).__name__ == "ValidationError"


@pytestmark_pydantic
def test_custom_strategies_beat_constraints_and_are_called_once():
    class ValidIntStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return 100

    class ValidStrStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return "abcde"

    class Model(BaseModel):
        value: int = PydanticField(ge=100, le=100)
        text: str = PydanticField(min_length=5, max_length=5)

    StrategyResolver.register(
        int,
        ValidIntStrategy,
        field_name="value",
    )
    StrategyResolver.register(
        str,
        ValidStrStrategy,
        field_name="text",
    )
    try:
        result = mock(Model, seed=42, use_faker=True)
    finally:
        StrategyResolver.unregister(int, field_name="value")
        StrategyResolver.unregister(str, field_name="text")

    assert result.value == 100
    assert result.text == "abcde"
    assert ValidIntStrategy.calls == 1
    assert ValidStrStrategy.calls == 1


@pytestmark_pydantic
def test_explicit_smartmock_field_beats_custom_strategy():
    class CustomStrategy(Strategy):
        calls = 0

        def generate(self, rng=None):
            type(self).calls += 1
            return 999

    class Model(BaseModel):
        value: Annotated[
            int,
            SmartmockField(min=5, max=5),
        ]

    StrategyResolver.register(
        int,
        CustomStrategy,
        field_name="value",
    )
    try:
        result = mock(Model, seed=1)
    finally:
        StrategyResolver.unregister(int, field_name="value")

    assert result.value == 5
    assert CustomStrategy.calls == 0


@pytestmark_pydantic
def test_unsupported_metadata_and_strict_native_generation():
    from annotated_types import Predicate
    from pydantic import AfterValidator, Strict, constr

    predicate_model = _constrained_model(Annotated[int, Predicate(lambda value: True)])
    with pytest.raises(
        ValueError,
        match="unsupported constraint metadata Predicate",
    ) as error:
        mock(predicate_model, seed=1)
    assert error.value.__cause__ is None

    validator_model = _constrained_model(Annotated[int, AfterValidator(lambda value: value)])
    with pytest.raises(
        ValueError,
        match="unsupported constraint metadata AfterValidator",
    ) as error:
        mock(validator_model, seed=1)
    assert error.value.__cause__ is None

    for factory in (
        lambda: constr(strip_whitespace=True),
        lambda: constr(to_upper=True),
        lambda: constr(to_lower=True),
    ):
        model = _constrained_model(factory())
        with pytest.raises(
            ValueError,
            match="unsupported constraint metadata",
        ) as error:
            mock(model, seed=1)
        assert error.value.__cause__ is None

    strict_model = _constrained_model(
        Annotated[int, Strict()],
        ge=1,
        le=3,
    )
    for seed in range(5):
        assert type(mock(strict_model, seed=seed).value) is int
    strict_string = _constrained_model(constr(strict=True))
    assert isinstance(mock(strict_string, seed=1).value, str)


@pytestmark_pydantic
def test_one_sided_and_extreme_magnitude_multiple_constraints():
    class Model(BaseModel):
        upper_int: int = PydanticField(le=19, multiple_of=5)
        lower_int: int = PydanticField(ge=1, multiple_of=7)
        upper_float: float = PydanticField(le=0.5, multiple_of=5)
        lower_float: float = PydanticField(ge=1.0, multiple_of=7)
        huge_float: float = PydanticField(
            le=1e308,
            multiple_of=0.1,
        )
        huge_positive: float = PydanticField(
            ge=1e300,
            le=1e308,
            multiple_of=10,
        )

    for seed in range(30):
        result = mock(Model, seed=seed)
        assert result.upper_int <= 19
        assert result.upper_int % 5 == 0
        assert result.lower_int >= 1
        assert result.lower_int % 7 == 0
        assert result.upper_float <= 0.5
        assert abs(result.upper_float - round(result.upper_float / 5) * 5) <= 1e-9
        assert result.lower_float >= 1.0
        assert abs(result.lower_float - round(result.lower_float / 7) * 7) <= 1e-9
        assert math.isfinite(result.huge_float)
        assert result.huge_float <= 1e308
        assert abs(result.huge_float - round(result.huge_float / 0.1) * 0.1) <= 1e-9
        assert 1e300 <= result.huge_positive <= 1e308
        assert abs(result.huge_positive - round(result.huge_positive / 10) * 10) <= 1e-9

    impossible = _constrained_model(
        float,
        ge=1e308,
        multiple_of=0.1,
    )
    with pytest.raises(
        ValueError,
        match="no float satisfies multiple_of",
    ) as error:
        mock(impossible, seed=1)
    assert error.value.__cause__ is None


@pytestmark_pydantic
def test_pydantic_version_specific_decimal_boundary_and_field_metadata():
    exact_bound = _constrained_model(
        Decimal,
        ge=0.1,
        le=0.1,
    )
    value = mock(exact_bound, seed=3).value
    if _is_pydantic_20():
        assert value == Decimal.from_float(0.1)
    else:
        assert value == Decimal("0.1")

    two_fields = _constrained_model(
        Annotated[
            int,
            PydanticField(ge=10),
            PydanticField(le=20),
        ]
    )
    for seed in range(10):
        value = mock(two_fields, seed=seed).value
        assert value >= 10
        if not _is_pydantic_20():
            assert value <= 20
