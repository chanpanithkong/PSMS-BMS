import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func  # noqa: F401
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

MONEY = Numeric(18, 4)
RATE = Numeric(12, 8)


def uuid_fk(target: str, nullable: bool = False, index: bool = False):
    return mapped_column(UUID(as_uuid=True), ForeignKey(target, ondelete="RESTRICT"), nullable=nullable, index=index)


def enum_check(column: str, values: tuple[str, ...], name: str | None = None) -> CheckConstraint:
    vals = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({vals})", name=name or f"ck_{column}_enum")


__all__ = ["MONEY", "RATE", "uuid_fk", "enum_check", "UUID", "JSONB", "Mapped", "mapped_column", "String", "Text",
           "Integer", "Numeric", "Date", "DateTime", "func", "uuid", "date", "datetime", "Decimal", "ForeignKey", "CheckConstraint"]
