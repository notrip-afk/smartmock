import random
import string
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from importlib import import_module
from typing import Any

_DATE_RANGE_DAYS = 10_000
_SECONDS_PER_DAY = 24 * 60 * 60
_DECIMAL_MAX_COEFFICIENT = 999_999
_DECIMAL_MAX_SCALE = 4


def get_rng(rng=None):
    """Return provided random generator or create a new one."""
    return rng if rng is not None else random.Random()


class Strategy:
    """Base class for all generation strategies."""

    def generate(self, rng=None) -> Any:
        raise NotImplementedError


class IntStrategy(Strategy):
    def generate(self, rng=None) -> int:
        rng = get_rng(rng)
        return rng.randint(18, 100)


class FloatStrategy(Strategy):
    def generate(self, rng=None) -> float:
        rng = get_rng(rng)
        return round(rng.uniform(1, 1000), 2)


class DecimalStrategy(Strategy):
    def generate(self, rng=None) -> Decimal:
        rng = get_rng(rng)
        sign = rng.choice((-1, 0, 1))
        coefficient = rng.randint(1, _DECIMAL_MAX_COEFFICIENT)
        scale = rng.randint(0, _DECIMAL_MAX_SCALE)
        return Decimal(f"{sign * coefficient}e-{scale}")


class StrStrategy(Strategy):
    def generate(self, rng=None) -> str:
        rng = get_rng(rng)
        return "".join(rng.choices(string.ascii_letters, k=10))


class BoolStrategy(Strategy):
    def generate(self, rng=None) -> bool:
        rng = get_rng(rng)
        return rng.choice([True, False])


class BytesStrategy(Strategy):
    def generate(self, rng=None) -> bytes:
        rng = get_rng(rng)
        return rng.randbytes(10)


class BytearrayStrategy(Strategy):
    def generate(self, rng=None) -> bytearray:
        rng = get_rng(rng)
        return bytearray(rng.randbytes(10))


class AnyStrategy(Strategy):
    def generate(self, rng=None) -> Any:
        rng = get_rng(rng)
        value_type = rng.choice((type(None), bool, int, float, str, bytes))
        if value_type is type(None):
            return None
        return StrategyResolver.resolve("value", value_type).generate(rng)


class NameStrategy(Strategy):
    def generate(self, rng=None) -> str:
        rng = get_rng(rng)

        first_names = [
            "Alex",
            "John",
            "Emma",
            "Sophia",
            "Michael",
            "Oliver",
            "Anna",
            "James",
        ]
        last_names = [
            "Smith",
            "Johnson",
            "Brown",
            "Taylor",
            "Wilson",
            "Anderson",
            "Thomas",
        ]

        return f"{rng.choice(first_names)} {rng.choice(last_names)}"


class EmailStrategy(Strategy):
    def generate(self, rng=None) -> str:
        rng = get_rng(rng)

        domains = ["example.com", "test.com", "mail.com"]
        username = "".join(rng.choices(string.ascii_lowercase + string.digits, k=8))

        return f"{username}@{rng.choice(domains)}"


class FakerStrategy(Strategy):
    def __init__(self, provider: str) -> None:
        self.provider = provider

    def generate(self, rng=None) -> str:
        try:
            faker_class = getattr(import_module("faker"), "Faker")
        except ModuleNotFoundError as exc:
            if exc.name != "faker":
                raise

            raise ImportError(
                "Faker support requires the optional dependency. "
                "Install it with `pip install smartmock[faker]`."
            ) from exc

        rng = get_rng(rng)
        faker = faker_class()
        faker.seed_instance(rng.getrandbits(64))
        return getattr(faker, self.provider)()


class AgeStrategy(Strategy):
    def generate(self, rng=None) -> int:
        rng = get_rng(rng)
        return rng.randint(18, 90)


class IDStrategy(Strategy):
    def generate(self, rng=None) -> int:
        rng = get_rng(rng)
        return rng.randint(1, 100000)


class UUIDStrategy(Strategy):
    def generate(self, rng=None) -> str:
        rng = get_rng(rng)
        return str(
            uuid.UUID(
                int=rng.getrandbits(128),
                version=4,
            )
        )


class DateStrategy(Strategy):
    def generate(self, rng=None) -> date:
        rng = get_rng(rng)
        start = date(2000, 1, 1)
        return start + timedelta(days=rng.randint(0, _DATE_RANGE_DAYS))


class DateTimeStrategy(Strategy):
    def generate(self, rng=None) -> datetime:
        rng = get_rng(rng)
        start = datetime(2000, 1, 1)
        max_seconds = (_DATE_RANGE_DAYS + 1) * _SECONDS_PER_DAY - 1
        return start + timedelta(seconds=rng.randint(0, max_seconds))


class TimeStrategy(Strategy):
    def generate(self, rng=None) -> time:
        rng = get_rng(rng)
        return time(
            hour=rng.randrange(24),
            minute=rng.randrange(60),
            second=rng.randrange(60),
            microsecond=rng.randrange(1_000_000),
        )


class StrategyResolver:
    """Resolve built-in and user-defined generation strategies."""

    FAKER_FIELD_STRATEGIES = {
        "name": "name",
        "first_name": "first_name",
        "last_name": "last_name",
        "email": "email",
        "address": "address",
        "city": "city",
        "country": "country",
        "phone": "phone_number",
        "company": "company",
        "job": "job",
        "username": "user_name",
    }

    FIELD_STRATEGIES = {
        "name": (str, NameStrategy),
        "email": (str, EmailStrategy),
        "age": (int, AgeStrategy),
        "id": (int, IDStrategy),
    }

    TYPE_STRATEGIES = {
        int: IntStrategy,
        float: FloatStrategy,
        Decimal: DecimalStrategy,
        str: StrStrategy,
        bool: BoolStrategy,
        bytes: BytesStrategy,
        bytearray: BytearrayStrategy,
        Any: AnyStrategy,
        date: DateStrategy,
        datetime: DateTimeStrategy,
        time: TimeStrategy,
    }

    CUSTOM_FIELD_STRATEGIES = {}
    CUSTOM_TYPE_STRATEGIES = {}

    @classmethod
    def register(
        cls,
        field_type: type,
        strategy_class: type[Strategy],
        *,
        field_name: str | None = None,
    ) -> None:
        """
        Register a custom strategy.

        If field_name is provided, the strategy applies only
        to that field name and type.

        Otherwise, the strategy applies to every field
        with the specified type.
        """

        if not isinstance(field_type, type):
            raise TypeError("field_type must be a type")

        if (
            not isinstance(strategy_class, type)
            or not issubclass(strategy_class, Strategy)
            or strategy_class is Strategy
        ):
            raise TypeError("strategy_class must be a subclass of Strategy")

        if field_name is not None:
            if not isinstance(field_name, str):
                raise TypeError("field_name must be a string")

            if not field_name.strip():
                raise ValueError("field_name cannot be empty")

            key = (field_name.lower(), field_type)
            cls.CUSTOM_FIELD_STRATEGIES[key] = strategy_class
            return

        cls.CUSTOM_TYPE_STRATEGIES[field_type] = strategy_class

    @classmethod
    def unregister(
        cls,
        field_type: type,
        *,
        field_name: str | None = None,
    ) -> bool:
        """Remove a previously registered custom strategy."""

        if not isinstance(field_type, type):
            raise TypeError("field_type must be a type")

        if field_name is not None:
            if not isinstance(field_name, str):
                raise TypeError("field_name must be a string")

            key = (field_name.lower(), field_type)

            return cls.CUSTOM_FIELD_STRATEGIES.pop(key, None) is not None

        return cls.CUSTOM_TYPE_STRATEGIES.pop(field_type, None) is not None

    @classmethod
    def _resolve_custom_strategy(
        cls,
        field_name: str,
        field_type: type,
    ) -> Strategy | None:
        normalized_name = field_name.lower()
        custom_field_strategy = cls.CUSTOM_FIELD_STRATEGIES.get((normalized_name, field_type))
        if custom_field_strategy is not None:
            return custom_field_strategy()

        custom_type_strategy = cls.CUSTOM_TYPE_STRATEGIES.get(field_type)
        if custom_type_strategy is not None:
            return custom_type_strategy()

        return None

    @classmethod
    def resolve(
        cls,
        field_name: str,
        field_type: type,
        *,
        use_faker: bool = False,
    ) -> Strategy:
        """Resolve a strategy based on field name and Python type."""

        if not isinstance(use_faker, bool):
            raise TypeError("use_faker must be a bool")

        normalized_name = field_name.lower()

        # 1. Custom strategy for a specific field.
        custom_field_strategy = cls.CUSTOM_FIELD_STRATEGIES.get((normalized_name, field_type))

        if custom_field_strategy is not None:
            return custom_field_strategy()

        faker_provider = (
            cls.FAKER_FIELD_STRATEGIES.get(normalized_name)
            if use_faker and field_type is str
            else None
        )

        if faker_provider is not None:
            custom_type_strategy = cls.CUSTOM_TYPE_STRATEGIES.get(field_type)

            if custom_type_strategy is not None:
                return custom_type_strategy()

            return FakerStrategy(faker_provider)

        # 2. Built-in strategy for a specific field.
        named_strategy = cls.FIELD_STRATEGIES.get(normalized_name)

        if named_strategy is not None:
            expected_type, strategy_class = named_strategy

            if field_type is expected_type:
                return strategy_class()

        # 3. Custom strategy for the entire type.
        custom_type_strategy = cls.CUSTOM_TYPE_STRATEGIES.get(field_type)

        if custom_type_strategy is not None:
            return custom_type_strategy()

        # 4. Built-in strategy for the entire type.
        strategy_class = cls.TYPE_STRATEGIES.get(field_type)

        if strategy_class is None:
            raise ValueError(f"No strategy found for field '{field_name}' with type {field_type!r}")

        return strategy_class()
