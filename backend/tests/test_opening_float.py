"""Opening float control (FR-CSH-001 AC2, FR-CSH-002): comparison with the previous closing, second-user
confirmation, and manager approval of any difference."""
from decimal import Decimal

import pytest

from tests.shop import on, policy, setup_shop


@pytest.fixture()
def shop(users):
    return setup_shop(users)


def _open(user, shop, day, amount, source="VAULT_TRANSFER", note=None, drawer="drawer_id"):
    body = {"drawer_id": shop[drawer], "opening_amount": amount, "opening_source": source}
    if note:
        body["note"] = note
    return on(user, day).post("/cashier-sessions", body)


def _close(user, session, day):
    r = on(user, day).post(f"/cashier-sessions/{session['id']}/close", {"counted_amount": session["summary"]["expected"]})
    assert r.status_code == 200 and r.json()["status"] == "CLOSED", r.text


def _decide(user, req_id, day, decision="APPROVE"):
    return on(user, day).post(f"/approval-requests/{req_id}/decision", {"decision": decision, "note": "checked"}, idem=None)


def test_previous_closing_is_carried_forward(users, shop):
    first = _open(users["cashier"], shop, "2027-03-01", "1000.00")
    assert first.status_code == 201 and first.json()["status"] == "OPEN", first.text
    _close(users["cashier"], first.json(), "2027-03-01")
    nxt = _open(users["cashier2"], shop, "2027-03-02", "1000.00", source="PREVIOUS_CLOSING")
    assert nxt.status_code == 201, nxt.text
    s = nxt.json()
    assert s["status"] == "OPEN" and Decimal(s["opening_expected_amount"]) == Decimal("1000")


def test_previous_closing_difference_needs_manager_approval(users, shop):
    first = _open(users["cashier"], shop, "2027-03-01", "1000.00").json()
    _close(users["cashier"], first, "2027-03-01")
    r = _open(users["cashier2"], shop, "2027-03-02", "990.00", source="PREVIOUS_CLOSING", note="10.00 short in bag")
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["status"] == "PENDING_OPENING" and s["opening_approval_request_id"], s
    # no transactions until approved
    t = on(users["cashier2"], "2027-03-02").post("/cash-transfers", {"from_type": "SESSION", "to_type": "VAULT",
                                                                    "amount": "10.00", "currency": "USD"})
    assert t.status_code in (409, 422), t.text
    req = s["opening_approval_request_id"]
    assert _decide(users["cashier2"], req, "2027-03-02").status_code == 403      # own session
    d = _decide(users["manager"], req, "2027-03-02")
    assert d.status_code == 200 and d.json()["status"] == "EXECUTED", d.text
    cur = on(users["cashier2"], "2027-03-02").get("/cashier-sessions/current").json()
    assert cur["status"] == "OPEN" and cur["id"] == s["id"]


def test_previous_closing_requires_a_closed_session(users, shop):
    r = _open(users["cashier"], shop, "2027-03-01", "1000.00", source="PREVIOUS_CLOSING")
    assert r.status_code == 422 and r.json()["rule_id"] == "FR-CSH-001", r.text


def test_second_user_confirms_vault_float(users, shop):
    policy(users, "cash.opening_confirmation_required", True)
    r = _open(users["cashier"], shop, "2027-03-01", "2000.00")
    assert r.status_code == 201 and r.json()["status"] == "PENDING_OPENING", r.text
    sid = r.json()["id"]
    own = on(users["cashier"], "2027-03-01").post(f"/cashier-sessions/{sid}/confirm-opening", {"counted_amount": "2000.00"})
    assert own.status_code == 403, own.text
    wrong = on(users["cashier2"], "2027-03-01").post(f"/cashier-sessions/{sid}/confirm-opening", {"counted_amount": "1990.00"})
    assert wrong.status_code == 422 and wrong.json()["rule_id"] == "FR-CSH-001", wrong.text
    ok = on(users["cashier2"], "2027-03-01").post(f"/cashier-sessions/{sid}/confirm-opening", {"counted_amount": "2000.00"})
    assert ok.status_code == 200, ok.text
    s = ok.json()
    assert s["status"] == "OPEN" and s["opening_confirmed_by"]["name"] == "Cashier2" and Decimal(s["opening_expected_amount"]) == Decimal("2000")
    again = on(users["manager"], "2027-03-01").post(f"/cashier-sessions/{sid}/confirm-opening", {"counted_amount": "2000.00"})
    assert again.status_code == 409


def test_other_source_needs_note_and_approval_and_rejection_cancels(users, shop):
    assert _open(users["cashier"], shop, "2027-03-01", "500.00", source="OTHER").status_code == 422
    r = _open(users["cashier"], shop, "2027-03-01", "500.00", source="OTHER", note="Owner handed float directly")
    s = r.json()
    assert r.status_code == 201 and s["status"] == "PENDING_OPENING" and s["opening_approval_request_id"], r.text
    assert _decide(users["manager"], s["opening_approval_request_id"], "2027-03-01", "REJECT").status_code == 200
    assert users["cashier"].get(f"/cashier-sessions/{s['id']}").json()["status"] == "CANCELLED"
    again = _open(users["cashier"], shop, "2027-03-01", "500.00")
    assert again.status_code == 201 and again.json()["status"] == "OPEN", again.text


def test_cashier_can_cancel_pending_opening(users, shop):
    policy(users, "cash.opening_confirmation_required", True)
    s = _open(users["cashier"], shop, "2027-03-01", "300.00").json()
    blocked = _open(users["cashier"], shop, "2027-03-01", "300.00", drawer="drawer2_id")
    assert blocked.status_code == 409          # one pending or open session per cashier (BR-CSH-001)
    c = on(users["cashier"], "2027-03-01").post(f"/cashier-sessions/{s['id']}/cancel-opening", {"reason": "Wrong drawer"})
    assert c.status_code == 200 and c.json()["status"] == "CANCELLED", c.text
    assert _open(users["cashier"], shop, "2027-03-01", "300.00", drawer="drawer2_id").status_code == 201
