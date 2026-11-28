"""Petty-cash operating expenses (FR-CSH-006): categories, receipt reference, approval above a threshold, separate reporting."""
from decimal import Decimal

import pytest

from tests.shop import on, open_session, policy, setup_shop

DAY = "2027-03-02"
CATS = [{"code": "UTILITIES", "name": "Electricity and water"}, {"code": "SUPPLIES", "name": "Office supplies"}]


@pytest.fixture()
def shop(users):
    return setup_shop(users)


def _exp(user, amount, category="SUPPLIES", receipt="INV-881", **kw):
    return on(user, DAY).post("/expenses", {"category_code": category, "amount": amount, "currency": "USD",
                                            "receipt_reference": receipt, "description": "Printer paper", **kw})


def _expected(user, sid):
    return Decimal(on(user, DAY).get(f"/cashier-sessions/{sid}").json()["summary"]["expected"])


def _decide(user, req, decision="APPROVE"):
    return on(user, DAY).post(f"/approval-requests/{req}/decision", {"decision": decision, "note": "checked receipt"}, idem=None)


def test_expenses_need_configured_categories_and_a_session(users, shop):
    assert _exp(users["cashier"], "10.00").status_code == 422                       # categories not configured
    policy(users, "expense.categories", CATS)
    r = _exp(users["cashier"], "10.00")
    assert r.status_code == 409 and r.json()["rule_id"] == "BR-CSH-001", r.text    # no open session
    sess = open_session(users["cashier"], shop, day=DAY)
    assert _exp(users["cashier"], "10.00", category="TRAVEL").status_code == 422
    assert _exp(users["cashier"], "10.00", receipt="   ").status_code == 422        # receipt reference required (AC1)
    assert _exp(users["custodian"], "10.00").status_code == 403                    # no expense.record
    # no threshold configured: every expense waits for approval and no cash leaves the drawer
    pend = _exp(users["cashier"], "5.00")
    assert pend.status_code == 201 and pend.json()["status"] == "PENDING_APPROVAL", pend.text
    assert _expected(users["cashier"], sess["id"]) == Decimal("5000")


def test_small_expense_posts_and_large_one_needs_approval(users, shop):
    policy(users, "expense.categories", CATS)
    policy(users, "expense.approval_threshold", {"USD": "50.00"})
    sess = open_session(users["cashier"], shop, day=DAY)
    small = _exp(users["cashier"], "20.00")
    assert small.status_code == 201 and small.json()["status"] == "POSTED", small.text
    assert _expected(users["cashier"], sess["id"]) == Decimal("4980")
    big = _exp(users["cashier"], "120.00", category="UTILITIES", receipt="EDC-2027-03")
    e = big.json()
    assert e["status"] == "PENDING_APPROVAL" and e["approval_request_id"], e
    assert _expected(users["cashier"], sess["id"]) == Decimal("4980")                 # unchanged until approved
    assert _decide(users["cashier"], e["approval_request_id"]).status_code == 403     # not own expense
    d = _decide(users["manager"], e["approval_request_id"])
    assert d.status_code == 200 and d.json()["status"] == "EXECUTED", d.text
    assert _expected(users["cashier"], sess["id"]) == Decimal("4860")
    movements = on(users["cashier"], DAY).get(f"/cashier-sessions/{sess['id']}").json()["movements"]
    assert sum(Decimal(m["amount"]) for m in movements if m["purpose"] == "EXPENSE") == Decimal("140")


def test_rejected_and_cancelled_expenses_move_no_cash(users, shop):
    policy(users, "expense.categories", CATS)
    policy(users, "expense.approval_threshold", {"USD": "50.00"})
    sess = open_session(users["cashier"], shop, day=DAY)
    a = _exp(users["cashier"], "90.00").json()
    assert _decide(users["manager"], a["approval_request_id"], "REJECT").status_code == 200
    b = _exp(users["cashier"], "95.00").json()
    assert on(users["cashier2"], DAY).post(f"/expenses/{b['id']}/cancel", {"reason": "not mine"}).status_code in (403, 404)
    c = on(users["cashier"], DAY).post(f"/expenses/{b['id']}/cancel", {"reason": "Supplier will invoice"})
    assert c.status_code == 200 and c.json()["status"] == "CANCELLED", c.text
    mine = {x["expense_number"]: x["status"] for x in on(users["cashier"], DAY).get("/expenses").json()["items"]}
    assert sorted(mine.values()) == ["CANCELLED", "REJECTED"]
    assert _expected(users["cashier"], sess["id"]) == Decimal("5000")
    assert _exp(users["cashier"], "6000.00").json()["status"] == "PENDING_APPROVAL"
    x = on(users["cashier"], DAY).get("/expenses").json()["items"][0]
    over = _decide(users["manager"], x["approval_request_id"])
    assert over.status_code == 422 and over.json()["code"] == "INSUFFICIENT_CASH", over.text   # never beyond the drawer


def test_expenses_are_reported_separately(users, shop):
    policy(users, "expense.categories", CATS)
    policy(users, "expense.approval_threshold", {"USD": "50.00"})
    open_session(users["cashier"], shop, day=DAY)
    _exp(users["cashier"], "20.00")
    _exp(users["cashier"], "30.00", category="UTILITIES", receipt="EDC-1")
    _exp(users["cashier"], "70.00")                                                    # pending: not reported as spent
    f = {"date_from": DAY, "date_to": DAY}
    rep = on(users["accountant"], DAY).post("/reports/FIN-09/runs", {"filters": f}, idem=None).json()
    assert rep["row_count"] == 2 and rep["totals"]["amount"]["USD"] == "50.0000", rep
    assert {r["category"] for r in rep["rows"]} == {"Office supplies", "Electricity and water"}
    fin8 = on(users["accountant"], DAY).post("/reports/FIN-08/runs", {"filters": f}, idem=None).json()["rows"]
    usd = next(r for r in fin8 if r["currency"] == "USD")
    assert Decimal(usd["operating_expenses"]) == Decimal("50")
    assert Decimal(usd["result_after_expenses"]) == Decimal(usd["operational_result"]) - Decimal("50")
    assert users["cashier"].post("/reports/FIN-09/runs", {"filters": f}).status_code == 403
