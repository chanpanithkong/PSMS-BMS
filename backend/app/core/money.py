"""Exact decimal money helpers (NFR-FIN-001). Floats are rejected everywhere."""
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation, getcontext
from typing import Annotated, Any

from pydantic import BeforeValidator, PlainSerializer

getcontext().prec = 28

ROUNDING_MODES = {"HALF_UP": ROUND_HALF_UP, "HALF_EVEN": ROUND_HALF_EVEN, "DOWN": ROUND_DOWN}

# ISO 4217 minor units. Which currencies are used is a policy decision (OQ-06); minor units are facts.
ISO_MINOR_UNITS = {"USD": 2, "KHR": 0, "THB": 2, "VND": 0, "EUR": 2}

ZERO = Decimal("0")


def to_decimal(value: Any) -> Decimal:
    if isinstance(value, float):
        raise TypeError("Floating point values are not accepted for money or rates")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        try:
            d = Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError("Invalid decimal string") from exc
        if not d.is_finite():
            raise ValueError("Invalid decimal string")
        return d
    raise TypeError("Decimal string expected")


def minor_units(currency: str) -> int:
    if currency not in ISO_MINOR_UNITS:
        raise ValueError(f"Unsupported currency {currency}")
    return ISO_MINOR_UNITS[currency]


def quantum(currency: str) -> Decimal:
    return Decimal(1).scaleb(-minor_units(currency))


def round_money(amount: Decimal, currency: str, mode: str = "HALF_UP") -> Decimal:
    return amount.quantize(quantum(currency), rounding=ROUNDING_MODES[mode])


def round_to_unit(amount: Decimal, unit: Decimal, mode: str = "HALF_UP") -> Decimal:
    if unit <= 0:
        raise ValueError("Rounding unit must be positive")
    return (amount / unit).quantize(Decimal(1), rounding=ROUNDING_MODES[mode]) * unit


def fmt(amount: Decimal | None, currency: str | None = None) -> str | None:
    """Serialise to a decimal string at currency precision when known."""
    if amount is None:
        return None
    if currency and currency in ISO_MINOR_UNITS:
        return str(amount.quantize(quantum(currency)))
    return format(amount.normalize(), "f") if amount == amount.to_integral() else str(amount)


def _validate(value: Any) -> Decimal:
    return to_decimal(value)


# Pydantic type: accepts decimal strings / ints, rejects floats, serialises as string.
DecimalStr = Annotated[Decimal, BeforeValidator(_validate), PlainSerializer(lambda v: str(v), return_type=str, when_used="json")]
