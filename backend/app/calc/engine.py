"""Loan calculation engine — the single authoritative calculation service (FR-CALC-001).

Pure functions only: no database, no HTTP, no clock. Callers supply contract terms (an immutable term version),
the ledger-derived state and the business date. All arithmetic uses Decimal (NFR-FIN-001).

Methods (SRS §4.5.2):
  M1  simple interest on an annual rate, basis ACT_365F | ACT_360 | ACT_ACT
  M2  simple interest on a monthly rate, pro-rated by day: DIV_30 | ACTUAL_MONTH
  M3  rate per started period (DAYS period_days | CALENDAR_MONTH), part periods charged in full
  M4  flat charge per term with early-redemption rule PRO_RATA_FLAT | FULL_TERM_FLAT
  M5  capitalisation of unpaid interest at renewal — modelled as a renewal option guarded by
      `capitalisation_permitted` (BR-INT-004), not as an accrual method.
Interest never compounds within a term: it is always computed on principal only.
"""
from __future__ import annotations

import math
from calendar import isleap, monthrange
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Iterable

from app.core.money import ROUNDING_MODES, ZERO, minor_units, quantum, round_money, round_to_unit

D = Decimal
COMPONENTS = ("FEE", "OVERDUE", "INTEREST", "PRINCIPAL")
METHODS = ("M1", "M2", "M3", "M4")
METHOD_RATE_UNIT = {"M1": "PER_YEAR", "M2": "PER_MONTH", "M3": "PER_PERIOD", "M4": "PER_TERM"}
METHOD_BASES = {"M1": ("ACT_365F", "ACT_360", "ACT_ACT"), "M2": ("DIV_30", "ACTUAL_MONTH")}
FEE_TRIGGERS_SUPPORTED = ("ORIGINATION", "RENEWAL", "LOST_TICKET", "REPRINT", "OTHER")


class CalculationError(ValueError):
    def __init__(self, message: str, rule_id: str | None = None):
        super().__init__(message)
        self.rule_id = rule_id


# --------------------------------------------------------------------------------------------- terms


@dataclass(frozen=True)
class FeeDef:
    fee_code: str
    trigger: str                    # ORIGINATION | RENEWAL | LOST_TICKET | REPRINT | OTHER
    calc_type: str                  # FIXED | PERCENT_PRINCIPAL | TIERED
    value: Decimal = ZERO           # amount for FIXED, rate for PERCENT_PRINCIPAL
    tiers: tuple[dict, ...] = ()    # [{"up_to": "1000.00"|None, "amount": "5.00"} | {"up_to":..., "rate": "0.01"}]
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    deduct_from_disbursement: bool = False
    waivable: bool = False


@dataclass(frozen=True)
class OverdueRule:
    type: str                       # NONE | DAILY_PERCENT_PRINCIPAL | FIXED_PER_PERIOD
    rate: Decimal | None = None     # daily rate for DAILY_PERCENT_PRINCIPAL
    amount: Decimal | None = None   # amount per period for FIXED_PER_PERIOD
    period_days: int | None = None
    cap: Decimal | None = None      # maximum total overdue charges per term version


@dataclass(frozen=True)
class RenewalRule:
    required_components: tuple[str, ...]      # subset of INTEREST, FEE, OVERDUE that must be paid
    new_term_basis: str                       # RENEWAL_DATE | PREVIOUS_MATURITY
    max_renewals: int
    principal_reduction_allowed: bool
    capitalisation: bool = False              # M5; additionally requires global permission
    post_grace_requires_approval: bool = True
    terms_source: str = "CURRENT_TERMS"       # CURRENT_TERMS | LATEST_PRODUCT_VERSION


@dataclass(frozen=True)
class Terms:
    currency: str
    interest_method: str
    rate: Decimal
    rate_unit: str
    day_count_basis: str | None
    period_type: str | None                   # M3: DAYS | CALENDAR_MONTH
    period_days: int | None
    min_charge_days: int
    term_length: int
    term_unit: str                            # DAYS | MONTHS
    maturity_adjustment: str                  # NONE | FOLLOWING_BUSINESS_DAY
    grace_days: int
    interest_accrual_end: str                 # NONE | MATURITY | GRACE_END
    flat_post_maturity: str | None            # M4: NONE | PER_STARTED_TERM
    early_redemption_rule: str                # INTEREST_TO_DATE | PRO_RATA_FLAT | FULL_TERM_FLAT
    overdue_rule: OverdueRule
    renewal_rule: RenewalRule
    allocation_order: tuple[str, ...]
    rounding_mode: str                        # HALF_UP | HALF_EVEN | DOWN
    cash_rounding_unit: Decimal | None
    partial_payment_allowed: bool
    min_partial_payment: Decimal | None
    charges_only_payment_allowed: bool
    overpayment_credit_allowed: bool
    fees: tuple[FeeDef, ...]
    # dates of this term version
    start_date: date                          # term start (maturity is computed from it)
    accrual_start_date: date                  # date interest accrual starts under this version
    maturity_date: date
    grace_end_date: date
    principal_at_start: Decimal


def validate_terms(t: Terms) -> list[str]:
    """Structural validation of a product/term definition. Returns a list of problems."""
    p: list[str] = []
    if t.interest_method not in METHODS:
        p.append("interest_method must be one of M1, M2, M3, M4")
        return p
    if t.rate_unit != METHOD_RATE_UNIT[t.interest_method]:
        p.append(f"rate_unit must be {METHOD_RATE_UNIT[t.interest_method]} for {t.interest_method}")
    if t.rate < 0:
        p.append("rate must not be negative")
    if t.interest_method in METHOD_BASES and t.day_count_basis not in METHOD_BASES[t.interest_method]:
        p.append(f"day_count_basis must be one of {', '.join(METHOD_BASES[t.interest_method])}")
    if t.interest_method == "M3":
        if t.period_type not in ("DAYS", "CALENDAR_MONTH"):
            p.append("period_type must be DAYS or CALENDAR_MONTH for M3")
        if t.period_type == "DAYS" and not (t.period_days and t.period_days > 0):
            p.append("period_days must be positive for M3 with DAYS periods")
    if t.interest_method == "M4":
        if t.early_redemption_rule not in ("PRO_RATA_FLAT", "FULL_TERM_FLAT"):
            p.append("early_redemption_rule must be PRO_RATA_FLAT or FULL_TERM_FLAT for M4")
        if t.flat_post_maturity not in ("NONE", "PER_STARTED_TERM"):
            p.append("flat_post_maturity must be NONE or PER_STARTED_TERM for M4")
    elif t.early_redemption_rule != "INTEREST_TO_DATE":
        p.append("early_redemption_rule must be INTEREST_TO_DATE for M1–M3")
    if t.min_charge_days < 0:
        p.append("min_charge_days must not be negative")
    if t.term_length <= 0 or t.term_unit not in ("DAYS", "MONTHS"):
        p.append("term must be a positive number of DAYS or MONTHS")
    if t.maturity_adjustment not in ("NONE", "FOLLOWING_BUSINESS_DAY"):
        p.append("maturity_adjustment must be NONE or FOLLOWING_BUSINESS_DAY")
    if t.grace_days < 0:
        p.append("grace_days must not be negative")
    if t.interest_accrual_end not in ("NONE", "MATURITY", "GRACE_END"):
        p.append("interest_accrual_end must be NONE, MATURITY or GRACE_END")
    if sorted(t.allocation_order) != sorted(COMPONENTS):
        p.append("allocation_order must list FEE, OVERDUE, INTEREST and PRINCIPAL exactly once")
    if t.rounding_mode not in ROUNDING_MODES:
        p.append("rounding_mode must be HALF_UP, HALF_EVEN or DOWN")
    try:
        minor_units(t.currency)
    except ValueError:
        p.append("unsupported currency")
    if t.cash_rounding_unit is not None and t.cash_rounding_unit <= 0:
        p.append("cash_rounding_unit must be positive when set")
    o = t.overdue_rule
    if o.type not in ("NONE", "DAILY_PERCENT_PRINCIPAL", "FIXED_PER_PERIOD"):
        p.append("overdue_rule.type must be NONE, DAILY_PERCENT_PRINCIPAL or FIXED_PER_PERIOD")
    if o.type == "DAILY_PERCENT_PRINCIPAL" and (o.rate is None or o.rate < 0):
        p.append("overdue_rule.rate is required for DAILY_PERCENT_PRINCIPAL")
    if o.type == "FIXED_PER_PERIOD" and (o.amount is None or o.amount < 0 or not o.period_days or o.period_days <= 0):
        p.append("overdue_rule.amount and period_days are required for FIXED_PER_PERIOD")
    if o.cap is not None and o.cap < 0:
        p.append("overdue_rule.cap must not be negative")
    r = t.renewal_rule
    if not set(r.required_components) <= {"INTEREST", "FEE", "OVERDUE"}:
        p.append("renewal_rule.required_components must be a subset of INTEREST, FEE, OVERDUE")
    if r.new_term_basis not in ("RENEWAL_DATE", "PREVIOUS_MATURITY"):
        p.append("renewal_rule.new_term_basis must be RENEWAL_DATE or PREVIOUS_MATURITY")
    if r.max_renewals < 0:
        p.append("renewal_rule.max_renewals must not be negative")
    if r.terms_source not in ("CURRENT_TERMS", "LATEST_PRODUCT_VERSION"):
        p.append("renewal_rule.terms_source must be CURRENT_TERMS or LATEST_PRODUCT_VERSION")
    for f in t.fees:
        if f.trigger not in FEE_TRIGGERS_SUPPORTED:
            p.append(f"fee {f.fee_code}: trigger {f.trigger} is not supported")
        if f.calc_type not in ("FIXED", "PERCENT_PRINCIPAL", "TIERED"):
            p.append(f"fee {f.fee_code}: calc_type must be FIXED, PERCENT_PRINCIPAL or TIERED")
        if f.calc_type == "TIERED" and not f.tiers:
            p.append(f"fee {f.fee_code}: tiers required")
        if f.value < 0:
            p.append(f"fee {f.fee_code}: value must not be negative")
        if f.deduct_from_disbursement and f.trigger != "ORIGINATION":
            p.append(f"fee {f.fee_code}: only origination fees may be deducted from disbursement")
    if t.min_partial_payment is not None and t.min_partial_payment < 0:
        p.append("min_partial_payment must not be negative")
    return p


# --------------------------------------------------------------------------------------------- dates


def add_months(d: date, months: int) -> date:
    """Same day number in the target month, or its last day (E18)."""
    y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
    return date(y, m + 1, min(d.day, monthrange(y, m + 1)[1]))


def next_business_day(d: date, holidays: Iterable[date] = (), non_working_weekdays: Iterable[int] = ()) -> date:
    hol, nww = set(holidays), set(non_working_weekdays)
    for _ in range(370):
        if d not in hol and d.weekday() not in nww:
            return d
        d += timedelta(days=1)
    raise CalculationError("No business day found within a year of the maturity date")


def maturity_date(start: date, term_length: int, term_unit: str, adjustment: str = "NONE",
                  holidays: Iterable[date] = (), non_working_weekdays: Iterable[int] = ()) -> date:
    if term_length <= 0:
        raise CalculationError("Term length must be positive")
    m = start + timedelta(days=term_length) if term_unit == "DAYS" else add_months(start, term_length)
    if adjustment == "FOLLOWING_BUSINESS_DAY":
        m = next_business_day(m, holidays, non_working_weekdays)
    return m


def grace_end(maturity: date, grace_days: int) -> date:
    return maturity + timedelta(days=grace_days)


def condition(as_of: date, maturity: date, grace_end_date: date) -> str:
    """Derived contract condition (BR-MAT-001): never stored as a manual flag."""
    if as_of < maturity:
        return "CURRENT"
    if as_of == maturity:
        return "MATURED"
    if as_of <= grace_end_date:
        return "IN_GRACE"
    return "OVERDUE"


def days_overdue(as_of: date, grace_end_date: date) -> int:
    return max(0, (as_of - grace_end_date).days)


# --------------------------------------------------------------------------------------------- fractions


def _year_fraction(start: date, end: date, basis: str) -> Decimal:
    days = (end - start).days
    if basis == "ACT_365F":
        return D(days) / D(365)
    if basis == "ACT_360":
        return D(days) / D(360)
    if basis == "ACT_ACT":
        frac, cur = ZERO, start
        while cur < end:
            boundary = min(end, date(cur.year + 1, 1, 1))
            frac += D((boundary - cur).days) / D(366 if isleap(cur.year) else 365)
            cur = boundary
        return frac
    raise CalculationError(f"Unsupported day-count basis {basis}")


def _month_fraction(start: date, end: date, basis: str) -> Decimal:
    if basis == "DIV_30":
        return D((end - start).days) / D(30)
    if basis == "ACTUAL_MONTH":
        frac, cur = ZERO, start
        while cur < end:
            boundary = min(end, add_months(date(cur.year, cur.month, 1), 1))
            frac += D((boundary - cur).days) / D(monthrange(cur.year, cur.month)[1])
            cur = boundary
        return frac
    raise CalculationError(f"Unsupported monthly basis {basis}")


# --------------------------------------------------------------------------------------------- state


@dataclass(frozen=True)
class LedgerState:
    """Ledger-derived balances of one contract (SRS §8.10) — all posted values."""
    principal: Decimal
    interest_due: Decimal = ZERO          # posted interest not yet allocated
    fees_due: Decimal = ZERO
    overdue_due: Decimal = ZERO
    cash_rounding_due: Decimal = ZERO
    credit: Decimal = ZERO                # customer credit (overpayment) not yet refunded/applied
    interest_paid_to: date | None = None  # None → accrual_start_date of the terms
    overdue_charged_to: date | None = None
    interest_posted_in_version: Decimal = ZERO   # for M4 and M3 bookkeeping
    overdue_posted_in_version: Decimal = ZERO    # for the overdue cap


@dataclass
class Accrual:
    amount: Decimal                       # rounded to minor unit, ready to post
    exact: Decimal
    period_from: date | None
    period_to: date | None                # new interest_paid_to / overdue_charged_to after posting
    detail: dict = field(default_factory=dict)
    explanation: str = ""


def _r(t: Terms, amount: Decimal) -> Decimal:
    return round_money(amount, t.currency, t.rounding_mode)


def _accrual_stop(t: Terms) -> date | None:
    return {"NONE": None, "MATURITY": t.maturity_date, "GRACE_END": t.grace_end_date}[t.interest_accrual_end]


def _effective_end(t: Terms, as_of: date) -> date:
    """Calculation end date after accrual-stop and minimum-charge rules (BR-INT-002)."""
    end = as_of
    stop = _accrual_stop(t)
    if stop is not None and end > stop:
        end = stop
    min_end = t.accrual_start_date + timedelta(days=t.min_charge_days)
    return max(end, min_end)


def _m3_boundary(t: Terms, k: int) -> date:
    if t.period_type == "CALENDAR_MONTH":
        return add_months(t.accrual_start_date, k)
    return t.accrual_start_date + timedelta(days=k * int(t.period_days or 0))


def _m3_periods_started(t: Terms, end: date) -> int:
    if end <= t.accrual_start_date:
        return 0
    if t.period_type == "DAYS":
        return math.ceil((end - t.accrual_start_date).days / int(t.period_days or 1))
    k = 0
    while _m3_boundary(t, k) < end:
        k += 1
    return k


def _m3_periods_covered(t: Terms, paid_to: date) -> int:
    if paid_to <= t.accrual_start_date:
        return 0
    if t.period_type == "DAYS":
        return (paid_to - t.accrual_start_date).days // int(t.period_days or 1)
    k = 0
    while _m3_boundary(t, k + 1) <= paid_to:
        k += 1
    return k


def accrued_interest(t: Terms, s: LedgerState, as_of: date) -> Accrual:
    """Interest not yet posted, from interest_paid_to to as_of, per the contract's method."""
    paid_to = s.interest_paid_to or t.accrual_start_date
    end = _effective_end(t, as_of)
    P, r, m = s.principal, t.rate, t.interest_method

    if m in ("M1", "M2"):
        if end <= paid_to:
            return Accrual(ZERO, ZERO, paid_to, paid_to, {"days": 0}, "No interest since last settlement")
        days = (end - paid_to).days
        if m == "M1":
            frac = _year_fraction(paid_to, end, t.day_count_basis or "")
            exact = P * r * frac
            divisor = {"ACT_365F": "365", "ACT_360": "360", "ACT_ACT": "365/366 by year"}[t.day_count_basis or ""]
            expl = f"{P} × {r} (annual) × {days} days ÷ {divisor}"
        else:
            frac = _month_fraction(paid_to, end, t.day_count_basis or "")
            exact = P * r * frac
            divisor = "30" if t.day_count_basis == "DIV_30" else "actual days in month"
            expl = f"{P} × {r} (monthly) × {days} days ÷ {divisor}"
        amt = _r(t, exact)
        detail = {"method": m, "basis": t.day_count_basis, "principal": str(P), "rate": str(r),
                  "days": days, "fraction": str(frac), "exact": str(exact), "rounded": str(amt),
                  "rounding_mode": t.rounding_mode, "min_charge_days": t.min_charge_days}
        return Accrual(amt, exact, paid_to, end, detail, f"{expl} = {exact} → {amt}")

    if m == "M3":
        needed = _m3_periods_started(t, end)
        covered = _m3_periods_covered(t, paid_to)
        n = max(0, needed - covered)
        if n == 0:
            return Accrual(ZERO, ZERO, paid_to, paid_to, {"periods": 0}, "No new period started since last settlement")
        exact = P * r * n
        amt = _r(t, exact)
        new_to = _m3_boundary(t, needed)
        detail = {"method": m, "period_type": t.period_type, "period_days": t.period_days, "principal": str(P),
                  "rate": str(r), "periods": n, "exact": str(exact), "rounded": str(amt),
                  "rounding_mode": t.rounding_mode}
        return Accrual(amt, exact, paid_to, new_to, detail,
                       f"{P} × {r} per period × {n} started period(s) = {exact} → {amt}")

    # M4 flat charge per term, computed on the principal at the start of this term version
    term_days = (t.maturity_date - t.accrual_start_date).days or 1
    d = (end - t.accrual_start_date).days
    full = t.principal_at_start * r
    if d < term_days:
        if t.early_redemption_rule == "FULL_TERM_FLAT":
            total_exact, how = full, "full-term flat charge (early redemption rule FULL_TERM_FLAT)"
        else:
            total_exact = full * D(d) / D(term_days)
            how = f"flat charge pro-rata {d}/{term_days} days (PRO_RATA_FLAT)"
    else:
        terms_started = math.ceil(D(d) / D(term_days)) if t.flat_post_maturity == "PER_STARTED_TERM" else 1
        total_exact = full * terms_started
        how = f"flat charge × {terms_started} term(s)"
    total = _r(t, total_exact)
    amt = max(ZERO, total - s.interest_posted_in_version)
    detail = {"method": m, "principal_at_start": str(t.principal_at_start), "rate": str(r), "days": d,
              "term_days": term_days, "total_flat_exact": str(total_exact), "total_flat": str(total),
              "already_posted": str(s.interest_posted_in_version), "rounded": str(amt),
              "rule": t.early_redemption_rule}
    return Accrual(amt, total_exact, paid_to, max(end, paid_to), detail,
                   f"{t.principal_at_start} × {r} — {how} = {total} less posted {s.interest_posted_in_version} → {amt}")


def accrued_overdue(t: Terms, s: LedgerState, as_of: date) -> Accrual:
    """Overdue charges after grace end (FR-CALC-004, BR-OVD-001/002)."""
    o = t.overdue_rule
    ge = t.grace_end_date
    charged_to = max(s.overdue_charged_to or ge, ge)
    if o.type == "NONE" or as_of <= ge:
        return Accrual(ZERO, ZERO, charged_to, charged_to, {"overdue_days": 0}, "No overdue charge")
    if o.type == "DAILY_PERCENT_PRINCIPAL":
        days = (as_of - charged_to).days
        if days <= 0:
            return Accrual(ZERO, ZERO, charged_to, charged_to, {"overdue_days": 0}, "No new overdue days")
        exact = s.principal * (o.rate or ZERO) * days
        new_to = as_of
        expl = f"{s.principal} × {o.rate} per day × {days} overdue day(s)"
    else:
        pd = int(o.period_days or 1)
        needed = math.ceil((as_of - ge).days / pd)
        covered = (charged_to - ge).days // pd
        n = max(0, needed - covered)
        if n == 0:
            return Accrual(ZERO, ZERO, charged_to, charged_to, {"periods": 0}, "No new overdue period")
        exact = (o.amount or ZERO) * n
        days = n * pd
        new_to = ge + timedelta(days=needed * pd)
        expl = f"{o.amount} × {n} overdue period(s)"
    amt = _r(t, exact)
    capped = False
    if o.cap is not None:
        room = max(ZERO, o.cap - s.overdue_posted_in_version)
        if amt > room:
            amt, capped = room, True
    detail = {"rule": o.type, "overdue_days_charged": days, "grace_end": ge.isoformat(), "exact": str(exact),
              "rounded": str(amt), "cap": str(o.cap) if o.cap is not None else None, "capped": capped}
    return Accrual(amt, exact, charged_to, new_to, detail, f"{expl} = {exact} → {amt}" + (" (capped)" if capped else ""))


# --------------------------------------------------------------------------------------------- fees


def fee_amount(f: FeeDef, principal: Decimal, t: Terms) -> Decimal:
    if f.calc_type == "FIXED":
        exact = f.value
    elif f.calc_type == "PERCENT_PRINCIPAL":
        exact = principal * f.value
    else:
        exact = None
        for tier in f.tiers:
            up_to = tier.get("up_to")
            if up_to is None or principal <= D(str(up_to)):
                exact = D(str(tier["amount"])) if "amount" in tier else principal * D(str(tier["rate"]))
                break
        if exact is None:
            raise CalculationError(f"No tier of fee {f.fee_code} applies to principal {principal}")
    if f.min_amount is not None:
        exact = max(exact, f.min_amount)
    if f.max_amount is not None:
        exact = min(exact, f.max_amount)
    return _r(t, exact)


def fees_for(t: Terms, trigger: str, principal: Decimal) -> list[tuple[FeeDef, Decimal]]:
    return [(f, fee_amount(f, principal, t)) for f in t.fees if f.trigger == trigger]


# --------------------------------------------------------------------------------------------- quotes


@dataclass
class Quote:
    as_of: date
    currency: str
    principal: Decimal
    interest_posted: Decimal
    interest_accrued: Decimal
    fees_due: Decimal
    overdue_posted: Decimal
    overdue_accrued: Decimal
    cash_rounding_due: Decimal
    credit: Decimal
    payoff: Decimal                    # exact sum of the lines above (credit subtracted)
    cash_rounding_adjustment: Decimal  # only for cash payments with a cash rounding unit
    cash_payable: Decimal
    condition: str
    days_overdue: int
    interest: Accrual
    overdue: Accrual
    explanation: list[str]

    def components_due(self) -> dict[str, Decimal]:
        return {"FEE": self.fees_due, "OVERDUE": self.overdue_posted + self.overdue_accrued,
                "INTEREST": self.interest_posted + self.interest_accrued, "PRINCIPAL": self.principal}

    def charges_due(self) -> Decimal:
        c = self.components_due()
        return c["FEE"] + c["OVERDUE"] + c["INTEREST"]


def quote(t: Terms, s: LedgerState, as_of: date, *, cash: bool = False) -> Quote:
    i = accrued_interest(t, s, as_of)
    o = accrued_overdue(t, s, as_of)
    # Customer credit is a refundable liability shown separately; it is not netted into the payoff.
    payoff = s.principal + s.interest_due + i.amount + s.fees_due + s.overdue_due + o.amount + s.cash_rounding_due
    adj = ZERO
    if cash and t.cash_rounding_unit:
        adj = round_to_unit(payoff, t.cash_rounding_unit, "HALF_UP") - payoff
    cond = condition(as_of, t.maturity_date, t.grace_end_date)
    q = quantum(t.currency)
    expl = [
        f"Principal outstanding: {s.principal.quantize(q)} {t.currency}",
        f"Interest posted and unpaid: {s.interest_due.quantize(q)}",
        f"Accrued interest {i.period_from} → {i.period_to}: {i.explanation}",
        f"Fees due: {s.fees_due.quantize(q)}",
        f"Overdue charges posted and unpaid: {s.overdue_due.quantize(q)}",
        f"Overdue charges accrued: {o.explanation}",
    ]
    if s.credit:
        expl.append(f"Customer credit held (refundable, not deducted): {s.credit.quantize(q)}")
    if adj:
        expl.append(f"Cash rounding to {t.cash_rounding_unit}: {adj:+}")
    expl.append(f"Total payable: {(payoff + adj).quantize(q)} {t.currency} (rounding {t.rounding_mode}, {minor_units(t.currency)} decimals)")
    return Quote(as_of, t.currency, s.principal, s.interest_due, i.amount, s.fees_due, s.overdue_due, o.amount,
                 s.cash_rounding_due, s.credit, payoff, adj, payoff + adj, cond,
                 days_overdue(as_of, t.grace_end_date), i, o, expl)


# --------------------------------------------------------------------------------------------- allocation


def allocate(amount: Decimal, due: dict[str, Decimal], order: Iterable[str]) -> tuple[dict[str, Decimal], Decimal]:
    """Allocate in the configured order; no component receives more than its due (BR-PAY-001).

    Returns (allocations, unallocated excess)."""
    if amount <= 0:
        raise CalculationError("Payment amount must be positive", "BR-PAY-003")
    remaining = amount
    out: dict[str, Decimal] = {}
    for comp in order:
        take = min(remaining, max(ZERO, due.get(comp, ZERO)))
        if take > 0:
            out[comp] = take
            remaining -= take
    return out, remaining


@dataclass
class ChargeLine:
    component: str                       # INTEREST | OVERDUE | FEE | PRINCIPAL | CASH_ROUNDING
    amount: Decimal
    period_from: date | None = None
    period_to: date | None = None
    fee_code: str | None = None
    detail: dict = field(default_factory=dict)


@dataclass
class PaymentPlan:
    charges: list[ChargeLine]
    allocations: dict[str, Decimal]       # includes CASH_ROUNDING (signed) and CREDIT when applicable
    interest_paid_to: date
    overdue_charged_to: date
    balances_after: dict[str, Decimal]
    payoff_before: Decimal
    remaining_after: Decimal
    is_full: bool
    cash_rounding: Decimal
    quote: Quote


def plan_payment(t: Terms, s: LedgerState, as_of: date, amount: Decimal, *, cash: bool) -> PaymentPlan:
    """Partial or full repayment (FR-CALC-008, FR-PAY-001/002/003)."""
    if amount <= 0:
        raise CalculationError("Payment amount must be positive", "BR-PAY-003")
    q = quote(t, s, as_of, cash=cash)
    charges: list[ChargeLine] = []
    if q.interest.amount > 0:
        charges.append(ChargeLine("INTEREST", q.interest.amount, q.interest.period_from, q.interest.period_to, None, q.interest.detail))
    if q.overdue.amount > 0:
        charges.append(ChargeLine("OVERDUE", q.overdue.amount, q.overdue.period_from, q.overdue.period_to, None, q.overdue.detail))
    due = q.components_due()
    cash_round = ZERO
    alloc_amount = amount
    # Full redemption in cash with a cash-rounding unit: the rounded amount settles everything (E16).
    if q.cash_rounding_adjustment and amount == q.cash_payable:
        cash_round = q.cash_rounding_adjustment
        alloc_amount = amount - cash_round
        charges.append(ChargeLine("CASH_ROUNDING", cash_round, None, None, None,
                                  {"unit": str(t.cash_rounding_unit), "payoff": str(q.payoff)}))
    total_due = q.payoff
    if total_due <= 0:
        raise CalculationError("Nothing is outstanding on this contract", "BR-PAY-004")
    if alloc_amount > total_due and not t.overpayment_credit_allowed:
        raise CalculationError(
            f"Payment exceeds the outstanding balance of {q.payoff.quantize(quantum(t.currency))}", "BR-PAY-004")
    is_full = alloc_amount >= total_due
    if not is_full:
        if not t.partial_payment_allowed:
            raise CalculationError("Partial payments are not permitted by the contract terms", "BR-PAY-002")
        if t.min_partial_payment is not None and amount < t.min_partial_payment:
            raise CalculationError(f"Partial payment is below the minimum of {t.min_partial_payment}", "BR-PAY-002")
        if amount < q.charges_due() and not t.charges_only_payment_allowed:
            raise CalculationError(
                f"Payment does not cover charges due of {q.charges_due().quantize(quantum(t.currency))}", "BR-PAY-002")
    allocations, excess = allocate(alloc_amount, due, t.allocation_order)
    if s.cash_rounding_due > 0 and excess > 0:
        take = min(excess, s.cash_rounding_due)
        allocations["CASH_ROUNDING"] = take
        excess -= take
    if cash_round:
        allocations["CASH_ROUNDING"] = allocations.get("CASH_ROUNDING", ZERO) + cash_round
    if excess > 0:
        allocations["CREDIT"] = excess
    after = {k: due[k] - allocations.get(k, ZERO) for k in COMPONENTS}
    return PaymentPlan(charges, allocations, max(q.interest.period_to or as_of, s.interest_paid_to or t.accrual_start_date),
                       q.overdue.period_to or t.grace_end_date, after, q.payoff, sum(after.values()), is_full,
                       cash_round, q)


# --------------------------------------------------------------------------------------------- renewal


@dataclass
class RenewalQuote:
    as_of: date
    required: dict[str, Decimal]          # components that must be paid now
    renewal_fees: list[tuple[FeeDef, Decimal]]
    principal_reduction: Decimal
    capitalised_interest: Decimal
    amount: Decimal                       # exact amount required
    cash_rounding_adjustment: Decimal
    cash_payable: Decimal
    new_principal: Decimal
    new_start_date: date
    new_maturity_date: date
    new_grace_end_date: date
    quote: Quote
    explanation: list[str]


def renewal_quote(t: Terms, s: LedgerState, as_of: date, *, principal_reduction: Decimal = ZERO,
                  capitalise: bool = False, capitalisation_permitted: bool = False, cash: bool = False,
                  new_terms: Terms | None = None, holidays: Iterable[date] = (),
                  non_working_weekdays: Iterable[int] = ()) -> RenewalQuote:
    """FR-CALC-011. `new_terms` is the term definition to apply for the new term (current or latest product)."""
    rr = t.renewal_rule
    if capitalise and not (rr.capitalisation and capitalisation_permitted):
        raise CalculationError("Capitalisation of unpaid interest is not permitted", "BR-INT-004")
    if principal_reduction < 0:
        raise CalculationError("Principal reduction must not be negative")
    if principal_reduction > 0 and not rr.principal_reduction_allowed:
        raise CalculationError("Principal reduction on renewal is not permitted by the renewal rule", "BR-REN-002")
    q = quote(t, s, as_of)
    due = q.components_due()
    if principal_reduction >= due["PRINCIPAL"]:
        raise CalculationError("Principal reduction must be less than principal outstanding; use redemption instead")
    required: dict[str, Decimal] = {}
    capitalised = ZERO
    for comp in ("FEE", "OVERDUE", "INTEREST"):
        if comp in rr.required_components:
            if comp == "INTEREST" and capitalise:
                capitalised = due["INTEREST"]
                continue
            required[comp] = due[comp]
    if capitalise and "INTEREST" not in rr.required_components:
        capitalised = due["INTEREST"]
    base = new_terms or t
    new_principal = due["PRINCIPAL"] - principal_reduction + capitalised
    rfees = fees_for(base, "RENEWAL", new_principal)
    amount = sum(required.values()) + sum(a for _, a in rfees) + principal_reduction
    adj = ZERO
    if cash and base.cash_rounding_unit and amount > 0:
        adj = round_to_unit(amount, base.cash_rounding_unit, "HALF_UP") - amount
    start = as_of if rr.new_term_basis == "RENEWAL_DATE" else max(t.maturity_date, as_of)
    new_mat = maturity_date(start, base.term_length, base.term_unit, base.maturity_adjustment, holidays, non_working_weekdays)
    new_ge = grace_end(new_mat, base.grace_days)
    qn = quantum(t.currency)
    expl = [f"{k.title()} due to {as_of}: {v.quantize(qn)}" for k, v in required.items()]
    expl += [f"Renewal fee {f.fee_code}: {a.quantize(qn)}" for f, a in rfees]
    if principal_reduction:
        expl.append(f"Principal reduction: {principal_reduction.quantize(qn)}")
    if capitalised:
        expl.append(f"Interest capitalised into principal (M5): {capitalised.quantize(qn)}")
    expl.append(f"New principal {new_principal.quantize(qn)}; new term {start} → {new_mat} (grace end {new_ge})")
    return RenewalQuote(as_of, required, rfees, principal_reduction, capitalised, amount, adj, amount + adj,
                        new_principal, start, new_mat, new_ge, q, expl)


def new_version_terms(base: Terms, *, start: date, accrual_start: date, maturity: date, grace_end_date: date,
                      principal: Decimal) -> Terms:
    return replace(base, start_date=start, accrual_start_date=accrual_start, maturity_date=maturity,
                   grace_end_date=grace_end_date, principal_at_start=principal)


# --------------------------------------------------------------------------------------------- preview


@dataclass
class Preview:
    maturity_date: date
    grace_end_date: date
    origination_fees: list[tuple[FeeDef, Decimal]]
    fees_deducted: Decimal
    net_disbursement: Decimal
    interest_to_maturity: Decimal
    payoff_at_maturity: Decimal
    explanation: list[str]


def preview(t: Terms, principal: Decimal) -> Preview:
    """New-contract preview (FR-CTR-001): maturity, fees, net disbursement, payoff at maturity."""
    fees = fees_for(t, "ORIGINATION", principal)
    deducted = sum((a for f, a in fees if f.deduct_from_disbursement), ZERO)
    collected = sum((a for f, a in fees if not f.deduct_from_disbursement), ZERO)
    if deducted >= principal:
        raise CalculationError("Fees deducted from disbursement must be less than the principal")
    s = LedgerState(principal=principal, fees_due=collected)
    q = quote(t, s, t.maturity_date)
    expl = [f"Maturity {t.maturity_date} ({t.term_length} {t.term_unit.lower()}), grace end {t.grace_end_date}",
            *[f"Origination fee {f.fee_code}: {a}{' (deducted from disbursement)' if f.deduct_from_disbursement else ''}" for f, a in fees],
            f"Net disbursement: {principal - deducted}", q.interest.explanation and f"Interest to maturity: {q.interest.explanation}",
            f"Payoff at maturity: {q.payoff}"]
    return Preview(t.maturity_date, t.grace_end_date, fees, deducted, principal - deducted, q.interest_accrued,
                   q.payoff, [e for e in expl if e])
