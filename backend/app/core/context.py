"""Per-request actor context passed from the API layer into services (services never touch HTTP)."""
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass
class Actor:
    user_id: uuid.UUID | None
    username: str | None
    branch_id: uuid.UUID | None
    roles: list[str] = field(default_factory=list)
    permissions: set[str] = field(default_factory=set)
    bands: dict[str, Decimal | None] = field(default_factory=dict)   # permission → max_amount (None = unlimited)
    request_id: str | None = None
    ip: str | None = None
    user_agent: str | None = None
    business_date: date | None = None
    branch_ids: list[uuid.UUID] = field(default_factory=list)       # permitted branches (FR-AUTH-011)

    def can(self, perm: str) -> bool:
        return perm in self.permissions

    def band(self, perm: str) -> Decimal | None:
        return self.bands.get(perm)


SYSTEM = Actor(user_id=None, username="system", branch_id=None, roles=["SYSTEM"])
