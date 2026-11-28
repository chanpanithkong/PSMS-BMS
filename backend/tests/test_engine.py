"""Calculation engine acceptance tests: SRS §4.5.6 examples E1–E18 and TST-001…TST-017.

Base data (illustrative only): P = 500.00 USD, start 2027-03-01, term 30 days, monthly rate 3 % (annual 36 %),
rounding HALF_UP to 0.01.
"""
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest

from app.calc import engine as E

START = date(2027, 3, 1)


def terms(**kw) -> E.Terms:
    method = kw.pop("method", "M2")
    rate = {"M1": D("0.36"), "M2": D("0.03"), "M3": D("0.03"), "M4": D("0.03")}[method]
    basis = {"M1": "ACT_365F", "M2": "DIV_30"}.get(method)
    base = dict(
        currency="USD", interest_method=method, rate=rate, rate_unit=E.METHOD_RATE_UNIT[method],
        day_count_basis=basis, period_type="DAYS" if method == "M3" else None,
        period_days=30 if method == "M3" else None, min_charge_days=0, term_length=30, term_unit="DAYS",
        maturity_adjustment="NONE", grace_days=0, interest_accrual_end="NONE",
        flat_post_maturity="NONE" if method == "M4" else None,
        early_redemption_rule="PRO_RATA_FLAT" if method == "M4" else "INTEREST_TO_DATE",
        overdue_rule=E.OverdueRule("NONE"),
        renewal_rule=E.RenewalRule(("INTEREST", "FEE", "OVERDUE"), "RENEWAL_DATE", 3, True),
        allocation_order=("FEE", "OVERDUE", "INTEREST", "PRINCIPAL"), rounding_mode="HALF_UP",
        cash_rounding_unit=None, partial_payment_allowed=True, min_partial_payment=None,
        charges_only_payment_allowed=True, overpayment_credit_allowed=False, fees=(),
        start_date=START, accrual_start_date=START, maturity_date=date(2027, 3, 31),
        grace_end_date=date(2027, 3, 31), principal_at_start=D("500.00"),
    )
    base.update(kw)
    t = E.Terms(**base)
    assert E.validate_terms(t) == [], E.validate_terms(t)
    return t


def state(p="500.00", **kw):
    return E.LedgerState(principal=D(p), **kw)


# ---------------------------------------------------------------- E1–E9 (TST-001…TST-009)

def test_e1_m1_act365_45_days():
    q = E.quote(terms(method="M1"), state(), date(2027, 4, 15))
    assert q.interest_accrued == D("22.19") and q.payoff == D("522.19")


def test_e2_m2_div30_45_days():
    q = E.quote(terms(method="M2"), state(), date(2027, 4, 15))
    assert q.interest_accrued == D("22.50") and q.payoff == D("522.50")


def test_e3_m3_started_periods():
    q = E.quote(terms(method="M3"), state(), date(2027, 4, 15))
    assert q.interest.detail["periods"] == 2 and q.interest_accrued == D("30.00") and q.payoff == D("530.00")


def test_e4_m4_full_term_early():
    t = terms(method="M4", early_redemption_rule="FULL_TERM_FLAT")
    assert E.quote(t, state(), date(2027, 3, 11)).interest_accrued == D("15.00")


def test_e5_m4_pro_rata_early():
    t = terms(method="M4", early_redemption_rule="PRO_RATA_FLAT")
    assert E.quote(t, state(), date(2027, 3, 11)).interest_accrued == D("5.00")


def test_e6_min_charge_same_day():
    q = E.quote(terms(method="M2", min_charge_days=15), state(), START)
    assert q.interest_accrued == D("7.50")


def _leap_terms(basis, start):
    return terms(method="M1", day_count_basis=basis, start_date=start, accrual_start_date=start,
                 maturity_date=E.maturity_date(start, 30, "DAYS"), grace_end_date=E.maturity_date(start, 30, "DAYS"))


def test_e7_leap_year_act_act():
    q = E.quote(_leap_terms("ACT_ACT", date(2028, 2, 1)), state(), date(2028, 3, 2))
    assert q.interest.detail["days"] == 30 and q.interest_accrued == D("14.75")


def test_e8_leap_year_act_365f():
    assert E.quote(_leap_terms("ACT_365F", date(2028, 2, 1)), state(), date(2028, 3, 2)).interest_accrued == D("14.79")


def test_e9_year_crossing_act_act():
    q = E.quote(_leap_terms("ACT_ACT", date(2027, 12, 17)), state(), date(2028, 1, 16))
    assert q.interest.exact.quantize(D("0.0000001")) == D("14.7743095")
    assert q.interest_accrued == D("14.77")


# ---------------------------------------------------------------- E10–E12, TST-010…013

def test_e10_e11_partial_repayment_then_redemption():
    t = terms(method="M2")
    plan = E.plan_payment(t, state(), date(2027, 3, 21), D("100.00"), cash=True)
    assert plan.allocations == {"INTEREST": D("10.00"), "PRINCIPAL": D("90.00")}
    assert plan.balances_after["PRINCIPAL"] == D("410.00") and plan.interest_paid_to == date(2027, 3, 21)
    assert sum(plan.allocations.values()) == D("100.00") and not plan.is_full
    after = state("410.00", interest_paid_to=plan.interest_paid_to)
    q = E.quote(t, after, date(2027, 4, 15))
    assert q.interest_accrued == D("10.25") and q.payoff == D("420.25")


def test_tst062_reversal_restores_e2():
    """FR-CALC-012: excluding the reversed allocations restores the original state → payoff equals E2."""
    t = terms(method="M2")
    restored = state("500.00", interest_paid_to=START)
    assert E.quote(t, restored, date(2027, 4, 15)).payoff == D("522.50")


def test_tst010_redemption_on_maturity_date():
    t = terms(method="M2", grace_days=7, grace_end_date=date(2027, 4, 7),
              overdue_rule=E.OverdueRule("DAILY_PERCENT_PRINCIPAL", rate=D("0.001")))
    q = E.quote(t, state(), date(2027, 3, 31))
    assert q.interest_accrued == D("15.00") and q.condition == "MATURED" and q.overdue_accrued == 0


def test_tst011_grace_boundary():
    t = terms(method="M2", grace_days=7, grace_end_date=date(2027, 4, 7),
              overdue_rule=E.OverdueRule("DAILY_PERCENT_PRINCIPAL", rate=D("0.001")))
    q7 = E.quote(t, state(), date(2027, 4, 7))
    q8 = E.quote(t, state(), date(2027, 4, 8))
    assert (q7.condition, q7.overdue_accrued) == ("IN_GRACE", D("0.00"))
    assert (q8.condition, q8.days_overdue, q8.overdue_accrued) == ("OVERDUE", 1, D("0.50"))


def test_e12_tst012_overdue_after_grace():
    t = terms(method="M2", grace_days=7, grace_end_date=date(2027, 4, 7),
              overdue_rule=E.OverdueRule("DAILY_PERCENT_PRINCIPAL", rate=D("0.001")))
    q = E.quote(t, state(), date(2027, 4, 15))
    assert q.overdue_accrued == D("4.00") and q.interest_accrued == D("22.50") and q.payoff == D("526.50")


def test_tst013_overdue_cap():
    t = terms(method="M2", grace_days=7, grace_end_date=date(2027, 4, 7),
              overdue_rule=E.OverdueRule("DAILY_PERCENT_PRINCIPAL", rate=D("0.001"), cap=D("10.00")))
    q = E.quote(t, state(), date(2027, 5, 17))  # 40 overdue days at 0.50
    assert q.overdue.detail["overdue_days_charged"] == 40 and q.overdue_accrued == D("10.00")
    # cap honoured across postings
    q2 = E.quote(t, state(overdue_charged_to=date(2027, 4, 27), overdue_posted_in_version=D("10.00")), date(2027, 5, 17))
    assert q2.overdue_accrued == D("0.00")


def test_overdue_fixed_per_period():
    t = terms(method="M2", grace_days=7, grace_end_date=date(2027, 4, 7),
              overdue_rule=E.OverdueRule("FIXED_PER_PERIOD", amount=D("3.00"), period_days=7))
    assert E.quote(t, state(), date(2027, 4, 15)).overdue_accrued == D("6.00")  # 8 days → 2 started weeks


# ---------------------------------------------------------------- E13–E15 renewal

def test_e13_renewal_at_maturity():
    fee = E.FeeDef("RENEWAL", "RENEWAL", "FIXED", D("2.00"))
    t = terms(method="M2", fees=(fee,))
    rq = E.renewal_quote(t, state(), date(2027, 3, 31))
    assert rq.required["INTEREST"] == D("15.00") and rq.amount == D("17.00")
    assert rq.new_principal == D("500.00") and rq.new_maturity_date == date(2027, 4, 30)


def test_e14_renewal_with_principal_reduction():
    fee = E.FeeDef("RENEWAL", "RENEWAL", "FIXED", D("2.00"))
    rq = E.renewal_quote(terms(method="M2", fees=(fee,)), state(), date(2027, 3, 31), principal_reduction=D("100.00"))
    assert rq.amount == D("117.00") and rq.new_principal == D("400.00")


def test_e15_capitalisation_only_when_permitted():
    rr = E.RenewalRule(("INTEREST", "FEE", "OVERDUE"), "RENEWAL_DATE", 3, True, capitalisation=True)
    t = terms(method="M2", renewal_rule=rr)
    rq = E.renewal_quote(t, state(), date(2027, 3, 31), capitalise=True, capitalisation_permitted=True)
    assert rq.new_principal == D("515.00") and rq.capitalised_interest == D("15.00") and rq.amount == D("0.00")


def test_tst015_capitalisation_disabled():
    with pytest.raises(E.CalculationError) as exc:
        E.renewal_quote(terms(method="M2"), state(), date(2027, 3, 31), capitalise=True, capitalisation_permitted=False)
    assert exc.value.rule_id == "BR-INT-004"


def test_renewal_from_previous_maturity():
    rr = E.RenewalRule(("INTEREST",), "PREVIOUS_MATURITY", 3, False)
    rq = E.renewal_quote(terms(method="M2", renewal_rule=rr), state(), date(2027, 3, 25))
    assert rq.new_start_date == date(2027, 3, 31) and rq.new_maturity_date == date(2027, 4, 30)


# ---------------------------------------------------------------- E16–E18 rounding and dates

def test_e16_tst016_khr_cash_rounding():
    t = terms(method="M2", currency="KHR", principal_at_start=D("1250000"), cash_rounding_unit=D("100"))
    s = state("1250000")
    q = E.quote(t, s, date(2027, 3, 18), cash=True)  # d = 17
    assert q.interest_accrued == D("21250")
    # interest-only view of cash rounding as in the SRS example
    assert E.round_to_unit(D("21250"), D("100")) == D("21300")
    assert q.cash_payable == D("1271300") and q.cash_rounding_adjustment == D("50")
    plan = E.plan_payment(t, s, date(2027, 3, 18), D("1271300"), cash=True)
    assert plan.is_full and plan.cash_rounding == D("50")
    assert sum(plan.allocations.values()) == D("1271300")
    assert any(c.component == "CASH_ROUNDING" and c.amount == D("50") for c in plan.charges)


@pytest.mark.parametrize("mode,expected", [("HALF_UP", "12.35"), ("HALF_EVEN", "12.34"), ("DOWN", "12.34")])
def test_e17_tst014_rounding_modes(mode, expected):
    from app.core.money import round_money
    assert round_money(D("12.345"), "USD", mode) == D(expected)


def test_e18_tst017_month_end_maturity():
    assert E.maturity_date(date(2027, 1, 31), 1, "MONTHS") == date(2027, 2, 28)
    assert E.maturity_date(date(2028, 1, 31), 1, "MONTHS") == date(2028, 2, 29)


def test_tst018_business_day_adjustment():
    m = E.maturity_date(START, 30, "DAYS", "FOLLOWING_BUSINESS_DAY", holidays=[date(2027, 3, 31), date(2027, 4, 1)])
    assert m == date(2027, 4, 2)


# ---------------------------------------------------------------- allocation and payment rules

def test_allocation_order_and_cap_per_component():
    alloc, excess = E.allocate(D("30"), {"FEE": D("5"), "OVERDUE": D("0"), "INTEREST": D("10"), "PRINCIPAL": D("100")},
                               ("FEE", "OVERDUE", "INTEREST", "PRINCIPAL"))
    assert alloc == {"FEE": D("5"), "INTEREST": D("10"), "PRINCIPAL": D("15")} and excess == 0


def test_overpayment_rejected_without_credit_policy():
    with pytest.raises(E.CalculationError) as exc:
        E.plan_payment(terms(), state(), date(2027, 3, 21), D("600.00"), cash=True)
    assert exc.value.rule_id == "BR-PAY-004"


def test_overpayment_as_credit_when_allowed():
    plan = E.plan_payment(terms(overpayment_credit_allowed=True), state(), date(2027, 3, 21), D("600.00"), cash=True)
    assert plan.is_full and plan.allocations["CREDIT"] == D("90.00")


def test_partial_not_allowed():
    with pytest.raises(E.CalculationError):
        E.plan_payment(terms(partial_payment_allowed=False), state(), date(2027, 3, 21), D("100.00"), cash=True)


def test_charges_only_rule():
    with pytest.raises(E.CalculationError):
        E.plan_payment(terms(charges_only_payment_allowed=False), state(), date(2027, 3, 21), D("5.00"), cash=True)


def test_full_payment_m2():
    plan = E.plan_payment(terms(), state(), date(2027, 4, 15), D("522.50"), cash=True)
    assert plan.is_full and plan.remaining_after == 0


def test_m3_partial_payment_does_not_double_charge_period():
    t = terms(method="M3")
    plan = E.plan_payment(t, state(), date(2027, 3, 21), D("100.00"), cash=True)
    assert plan.allocations["INTEREST"] == D("15.00") and plan.interest_paid_to == date(2027, 3, 31)
    q = E.quote(t, state("415.00", interest_paid_to=plan.interest_paid_to), date(2027, 3, 25))
    assert q.interest_accrued == 0


def test_m4_posted_interest_not_charged_twice():
    t = terms(method="M4", early_redemption_rule="FULL_TERM_FLAT")
    q = E.quote(t, state(interest_paid_to=date(2027, 3, 11), interest_posted_in_version=D("15.00")), date(2027, 3, 20))
    assert q.interest_accrued == 0


def test_interest_stops_at_maturity_when_configured():
    t = terms(method="M2", interest_accrual_end="MATURITY")
    assert E.quote(t, state(), date(2027, 4, 15)).interest_accrued == D("15.00")


def test_fee_types():
    t = terms()
    assert E.fee_amount(E.FeeDef("A", "ORIGINATION", "PERCENT_PRINCIPAL", D("0.01"), min_amount=D("6")), D("500"), t) == D("6.00")
    tiers = ({"up_to": "100", "amount": "1"}, {"up_to": None, "rate": "0.02"})
    assert E.fee_amount(E.FeeDef("B", "ORIGINATION", "TIERED", tiers=tiers), D("500"), t) == D("10.00")


def test_preview_net_disbursement():
    fee = E.FeeDef("DOC", "ORIGINATION", "FIXED", D("5.00"), deduct_from_disbursement=True)
    p = E.preview(terms(fees=(fee,)), D("500.00"))
    assert p.net_disbursement == D("495.00") and p.interest_to_maturity == D("15.00") and p.payoff_at_maturity == D("515.00")


def test_validation_rejects_wrong_rate_unit():
    t = replace(terms(), rate_unit="PER_YEAR")
    assert any("rate_unit" in p for p in E.validate_terms(t))


def test_no_float_accepted():
    from app.core.money import to_decimal
    with pytest.raises(TypeError):
        to_decimal(0.1)
