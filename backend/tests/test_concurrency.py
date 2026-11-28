"""Concurrency control on contract balances (FR-PAY-008, TST-034, NFR-CON-002).

Requests run in parallel threads, each through its own TestClient and its own database connection, so the row locks
taken by the services are exercised exactly as two counters posting at the same moment would exercise them.
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from sqlalchemy import select, text

from tests.shop import active_contract, on, open_session, setup_shop

DAY = "2027-03-21"


@pytest.fixture()
def shop(users):
    return setup_shop(users)


def _parallel(*calls):
    """Start every call at the same instant (barrier) and return their responses in order."""
    gate = threading.Barrier(len(calls))

    def run(fn):
        gate.wait()
        return fn()
    with ThreadPoolExecutor(len(calls)) as pool:
        return [f.result(timeout=60) for f in [pool.submit(run, fn) for fn in calls]]


def _integrity(contract_id):
    from app.core.db import SessionLocal
    from app.models.contracts import PawnContract
    from app.services import collections
    with SessionLocal() as db:
        branch = db.execute(select(PawnContract.branch_id).where(PawnContract.id == contract_id)).scalar_one()
        return collections.integrity_check(db, branch)


def _ledger(contract_id):
    """Posted payments and active allocations on the contract, read straight from the database."""
    from app.core.db import SessionLocal
    from app.models.contracts import Payment, PaymentAllocation
    with SessionLocal() as db:
        pays = db.execute(select(Payment).where(Payment.contract_id == contract_id, Payment.status == "POSTED")).scalars().all()
        allocs = db.execute(select(PaymentAllocation).where(PaymentAllocation.contract_id == contract_id,
                                                            PaymentAllocation.status == "ACTIVE")).scalars().all()
        return ([(p.amount, p.interest_paid_to_before, p.interest_paid_to_after) for p in pays],
                [(a.component, a.amount, a.period_from, a.period_to) for a in allocs])


def _pay(user, cid, amount, sess, key=True):
    return lambda: on(user, DAY).post(f"/contracts/{cid}/payments", {"amount": amount, "currency": "USD", "method": "CASH",
                                                                     "cashier_session_id": sess["id"]}, idem=key)


def _second_cashier(users, shop):
    return open_session(users["cashier2"], shop, drawer="drawer2_id", day=DAY)


def test_two_simultaneous_partial_payments_are_serialised(users, shop):
    """TST-034: both payments post, the second is allocated against the balance left by the first (no double
    allocation of the same interest), and the ledger stays consistent."""
    cid, _, sess, _ = active_contract(users, shop)
    sess2 = _second_cashier(users, shop)
    before = on(users["cashier"], DAY).get(f"/contracts/{cid}/quote").json()
    a, b = _parallel(_pay(users["cashier"], cid, "60.00", sess), _pay(users["cashier2"], cid, "70.00", sess2))
    assert a.status_code == 201 and b.status_code == 201, (a.text, b.text)
    after = on(users["cashier"], DAY).get(f"/contracts/{cid}/quote").json()
    assert Decimal(before["total"]) - Decimal(after["total"]) == Decimal("130.00"), (before, after)
    pays, allocs = _ledger(cid)
    assert len(pays) == 2 and sum(a[1] for a in allocs) == Decimal("130.00")
    interest = sum(a[1] for a in allocs if a[0] == "INTEREST")
    assert interest == Decimal(before["interest_accrued"]), "interest allocated twice or not at all"
    # the payment that ran second started from the interest-paid-to date the first one left behind
    first, second = sorted(pays, key=lambda p: p[1])
    assert second[1] == first[2], pays
    assert not _integrity(cid)["differences"]


def test_simultaneous_redemptions_only_one_succeeds(users, shop):
    """Two counters redeem the same contract at once: exactly one redemption posts, the other is refused."""
    cid, _, sess, _ = active_contract(users, shop)
    sess2 = _second_cashier(users, shop)
    payoff = on(users["cashier"], DAY).get(f"/contracts/{cid}/quote", params={"method": "CASH"}).json()
    amount = payoff.get("cash_payable") or payoff["total"]

    def redeem(user, s):
        return lambda: on(user, DAY).post(f"/contracts/{cid}/redeem", {"amount": amount, "currency": "USD", "method": "CASH",
                                                                       "cashier_session_id": s["id"]})
    res = _parallel(redeem(users["cashier"], sess), redeem(users["cashier2"], sess2))
    codes = sorted(r.status_code for r in res)
    assert codes[0] == 201 and codes[1] in (409, 422), [r.text for r in res]
    assert len(_ledger(cid)[0]) == 1
    assert not _integrity(cid)["differences"]


def test_same_idempotency_key_sent_twice_at_once_posts_once(users, shop):
    """A double-click that reaches the server twice in parallel: one payment, the other request replays or is told
    the first is in progress (FR-PAY-007, NFR-CON-002)."""
    cid, _, sess, _ = active_contract(users, shop)
    key = "6f1c2b9e-4d3a-4c55-9a77-0d2b1e8f3a10"
    res = _parallel(_pay(users["cashier"], cid, "40.00", sess, key), _pay(users["cashier"], cid, "40.00", sess, key))
    assert sorted(r.status_code for r in res)[0] == 201, [r.text for r in res]
    assert all(r.status_code in (201, 409) for r in res), [r.text for r in res]
    assert len(_ledger(cid)[0]) == 1


def test_payment_waits_for_a_lock_held_on_the_contract(users, shop):
    """Deterministic check that posting takes the contract row lock: while another transaction holds it, the payment
    does not complete; once released it posts against the committed state."""
    from app.core.db import engine
    cid, _, sess, _ = active_contract(users, shop)
    with engine.connect() as conn:
        tx = conn.begin()
        conn.execute(text("SELECT id FROM pawn_contracts WHERE id = :id FOR UPDATE"), {"id": cid})
        with ThreadPoolExecutor(1) as pool:
            fut = pool.submit(_pay(users["cashier"], cid, "25.00", sess))
            time.sleep(1.0)
            assert not fut.done(), "payment did not wait for the contract lock"
            tx.rollback()
            r = fut.result(timeout=30)
    assert r.status_code == 201, r.text
    assert not _integrity(cid)["differences"]
