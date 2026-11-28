"""Outstanding balance recalculation (FR-PAY-012, NFR-INT-004): cached contract fields are recomputed from the ledger
and term history by the integrity check, and any difference is reported."""
import pytest
from sqlalchemy import text

from tests.shop import active_contract, on, setup_shop


@pytest.fixture()
def shop(users):
    return setup_shop(users)


def _check():
    from sqlalchemy import select

    from app.core.db import SessionLocal
    from app.models.auth import Branch
    from app.services import collections
    with SessionLocal() as db:
        return [r for b in db.execute(select(Branch.id)).scalars() for r in [collections.integrity_check(db, b)]]


def _tamper(sql, cid):
    from app.core.db import engine
    with engine.begin() as conn:
        conn.execute(text(sql), {"id": cid})


def test_clean_after_payments(users, shop):
    cid, _, sess, _ = active_contract(users, shop)
    for day, amount in (("2027-03-11", "10.00"), ("2027-03-21", "60.00")):
        r = on(users["cashier"], day).post(f"/contracts/{cid}/payments", {"amount": amount, "currency": "USD", "method": "CASH",
                                                                         "cashier_session_id": sess["id"]})
        assert r.status_code == 201, r.text
    (rep,) = _check()
    assert rep["checked_contracts"] == 1 and rep["differences"] == []


@pytest.mark.integrity_differences_expected
@pytest.mark.parametrize("sql, field", [
    ("UPDATE pawn_contracts SET interest_paid_to = interest_paid_to + 3 WHERE id = :id", "interest_paid_to"),
    ("UPDATE pawn_contracts SET overdue_charged_to = DATE '2027-03-05' WHERE id = :id", "overdue_charged_to"),
    ("UPDATE pawn_contracts SET maturity_date = maturity_date + 30 WHERE id = :id", "maturity_date"),
    ("UPDATE pawn_contracts SET grace_end_date = grace_end_date + 7 WHERE id = :id", "grace_end_date"),
    ("UPDATE pawn_contracts SET renewal_count = 2 WHERE id = :id", "renewal_count"),
])
def test_tampered_cache_is_reported(users, shop, sql, field):
    cid, _, sess, _ = active_contract(users, shop)
    r = on(users["cashier"], "2027-03-11").post(f"/contracts/{cid}/payments", {"amount": "10.00", "currency": "USD",
                                                                              "method": "CASH", "cashier_session_id": sess["id"]})
    assert r.status_code == 201, r.text
    _tamper(sql, cid)
    (rep,) = _check()
    diffs = [d for d in rep["differences"] if d["type"] == "CACHE_MISMATCH"]
    assert [d["field"] for d in diffs] == [field], rep
    assert diffs[0]["cached"] != diffs[0]["recomputed"]
