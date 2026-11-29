"""Property-based tests of the calculation engine (Hypothesis): invariants that must hold for any amount, date and method,
complementing the fixed SRS examples in test_engine.py."""
from datetime import date, timedelta
from decimal import Decimal as D

from hypothesis import HealthCheck, assume, given, settings, strategies as st

from app.calc import engine as E
from tests.test_engine import START, state, terms

SETTINGS = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
CENT = D("0.01")
money = st.decimals(min_value=D("0.01"), max_value=D("50000.00"), places=2, allow_nan=False, allow_infinity=False)
methods = st.sampled_from(["M1", "M2", "M3", "M4"])
days = st.integers(min_value=0, max_value=400)
COMPONENTS = ("FEE", "OVERDUE", "INTEREST", "PRINCIPAL")


@SETTINGS
@given(amount=money, due=st.fixed_dictionaries({c: st.decimals(min_value=D("0"), max_value=D("20000"), places=2) for c in COMPONENTS}),
       order=st.permutations(COMPONENTS))
def test_allocation_conserves_money_and_respects_order(amount, due, order):
    alloc, excess = E.allocate(amount, due, order)
    assert sum(alloc.values(), D(0)) + excess == amount                 # nothing created or lost
    assert all(alloc[c] <= due[c] for c in alloc)                        # BR-PAY-001: never more than due
    assert excess == max(D(0), amount - sum(due.values()))
    for i, c in enumerate(order):                                         # a later component is paid only once earlier ones are settled
        if alloc.get(c):
            assert all(alloc.get(p, D(0)) == due[p] for p in order[:i])


@SETTINGS
@given(method=methods, principal=money, d1=days, d2=days)
def test_interest_never_decreases_with_time_and_payoff_covers_principal(method, principal, d1, d2):
    t = terms(method=method, principal_at_start=principal)
    s = state(str(principal))
    a, b = sorted((d1, d2))
    qa, qb = E.quote(t, s, START + timedelta(days=a)), E.quote(t, s, START + timedelta(days=b))
    assert D(0) <= qa.interest_accrued <= qb.interest_accrued
    for q in (qa, qb):
        assert q.payoff >= q.principal == principal
        assert q.payoff == q.principal + q.interest_posted + q.interest_accrued + q.fees_due + q.overdue_posted \
            + q.overdue_accrued + q.cash_rounding_due
        assert q.interest_accrued == q.interest_accrued.quantize(CENT)   # posted amounts are whole cents


@SETTINGS
@given(method=methods, principal=money, d=days, share=st.floats(min_value=0.001, max_value=1.0))
def test_payment_plan_balances_add_up(method, principal, d, share):
    t = terms(method=method, principal_at_start=principal)
    as_of = START + timedelta(days=d)
    payoff = E.quote(t, state(str(principal)), as_of).payoff
    amount = max(CENT, (payoff * D(str(share))).quantize(CENT))
    plan = E.plan_payment(t, state(str(principal)), as_of, amount, cash=False)
    assert sum(plan.allocations.values(), D(0)) == amount
    assert all(v >= 0 for v in plan.balances_after.values())
    assert plan.remaining_after == plan.payoff_before - amount
    assert plan.is_full == (amount == payoff) == (plan.remaining_after == 0)
    # the interest-paid-to date never moves backwards
    assert plan.interest_paid_to >= t.accrual_start_date


@SETTINGS
@given(method=methods, principal=money, d=days)
def test_overpayment_is_refused_unless_credit_allowed(method, principal, d):
    t = terms(method=method, principal_at_start=principal)
    as_of = START + timedelta(days=d)
    payoff = E.quote(t, state(str(principal)), as_of).payoff
    try:
        E.plan_payment(t, state(str(principal)), as_of, payoff + CENT, cash=False)
        raise AssertionError("overpayment accepted")
    except E.CalculationError as e:
        assert e.rule_id == "BR-PAY-004"
    from dataclasses import replace
    plan = E.plan_payment(replace(t, overpayment_credit_allowed=True), state(str(principal)), as_of, payoff + CENT, cash=False)
    assert plan.allocations["CREDIT"] == CENT and plan.remaining_after == 0


@SETTINGS
@given(start=st.dates(min_value=date(2024, 1, 1), max_value=date(2035, 12, 31)), months=st.integers(min_value=0, max_value=36))
def test_add_months_lands_in_the_right_month_without_overshooting(start, months):
    r = E.add_months(start, months)
    assert (r.year * 12 + r.month) - (start.year * 12 + start.month) == months
    assert r.day <= start.day
    assume(start.day <= 28)
    assert r.day == start.day
