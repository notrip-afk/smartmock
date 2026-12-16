
from dataclasses import dataclass

from smartmock import Field, mock


@dataclass
class User:
    name: str
    age: int = Field(min=18, max=65)

    role: str = Field(
        choices=["admin", "user", "guest"]
    )

    country: str = Field(default="Germany")

    token: str = Field(
        factory=lambda: "custom-token"
    )


user1 = mock(User, seed=42)
user2 = mock(User, seed=42)

print("USER 1:", user1)
print("USER 2:", user2)

print("\nSame generated data:", user1 == user2)
