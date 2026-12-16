
import random
import string
import uuid

from datetime import date, datetime, timedelta
from typing import Any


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


class NameStrategy(Strategy):
    def generate(self, rng=None) -> str:
        rng = get_rng(rng)

        first_names = [
            "Alex", "John", "Emma", "Sophia",
            "Michael", "Oliver", "Anna", "James",
        ]
        last_names = [
            "Smith", "Johnson", "Brown", "Taylor",
            "Wilson", "Anderson", "Thomas",
        ]

        return f"{rng.choice(first_names)} {rng.choice(last_names)}"


class EmailStrategy(Strategy):
    def generate(self, rng=None) -> str:
        rng = get_rng(rng)

        domains = ["example.com", "test.com", "mail.com"]
        username = "".join(
            rng.choices(string.ascii_lowercase + string.digits, k=8)
        )

        return f"{username}@{rng.choice(domains)}"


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
        return str(uuid.UUID(
            int=rng.getrandbits(128),
            version=4,
        ))


class DateStrategy(Strategy):
    def generate(self, rng=None) -> date:
        rng = get_rng(rng)
        start = date(2000, 1, 1)
        return start + timedelta(days=rng.randint(0, 10000))


class DateTimeStrategy(Strategy):
    def generate(self, rng=None) -> datetime:
        rng = get_rng(rng)
        start = datetime(2000, 1, 1)
        return start + timedelta(
            seconds=rng.randint(0, 315360000)
        )


class StrategyResolver:
    """Resolve built-in and user-defined generation strategies."""

    FIELD_STRATEGIES = {
        "name": (str, NameStrategy),
        "email": (str, EmailStrategy),
        "age": (int, AgeStrategy),
        "id": (int, IDStrategy),
    }

    TYPE_STRATEGIES = {
        int: IntStrategy,
        float: FloatStrategy,
        str: StrStrategy,
        bool: BoolStrategy,
        bytes: BytesStrategy,
        date: DateStrategy,
        datetime: DateTimeStrategy,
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
            raise TypeError(
                "strategy_class must be a subclass of Strategy"
            )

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

            return (
                cls.CUSTOM_FIELD_STRATEGIES.pop(key, None)
                is not None
            )

        return (
            cls.CUSTOM_TYPE_STRATEGIES.pop(field_type, None)
            is not None
        )

    @classmethod
    def resolve(cls, field_name: str, field_type: type) -> Strategy:
        """Resolve a strategy based on field name and Python type."""

        normalized_name = field_name.lower()

        # 1. Custom strategy for a specific field.
        custom_field_strategy = cls.CUSTOM_FIELD_STRATEGIES.get(
            (normalized_name, field_type)
        )

        if custom_field_strategy is not None:
            return custom_field_strategy()

        # 2. Built-in strategy for a specific field.
        named_strategy = cls.FIELD_STRATEGIES.get(normalized_name)

        if named_strategy is not None:
            expected_type, strategy_class = named_strategy

            if field_type is expected_type:
                return strategy_class()

        # 3. Custom strategy for the entire type.
        custom_type_strategy = cls.CUSTOM_TYPE_STRATEGIES.get(
            field_type
        )

        if custom_type_strategy is not None:
            return custom_type_strategy()

        # 4. Built-in strategy for the entire type.
        strategy_class = cls.TYPE_STRATEGIES.get(field_type)

        if strategy_class is None:
            raise ValueError(
                f"No strategy found for field '{field_name}' "
                f"with type {field_type!r}"
            )

        return strategy_class()
