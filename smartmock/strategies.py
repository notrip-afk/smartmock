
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
    """Resolve a strategy based on field name and Python type."""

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
        date: DateStrategy,
        datetime: DateTimeStrategy,
    }

    @classmethod
    def resolve(cls, field_name: str, field_type: type) -> Strategy:
        normalized_name = field_name.lower()

        named_strategy = cls.FIELD_STRATEGIES.get(normalized_name)

        if named_strategy is not None:
            expected_type, strategy_class = named_strategy

            if field_type is expected_type:
                return strategy_class()

        strategy_class = cls.TYPE_STRATEGIES.get(field_type)

        if strategy_class is None:
            raise ValueError(
                f"No strategy found for field '{field_name}' "
                f"with type {field_type!r}"
            )

        return strategy_class()
