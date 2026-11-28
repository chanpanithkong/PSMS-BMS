"""Contract amendments (FR-CTR-011, BR-CTR-003) on the illustrative M2 contract: P 500, 3 %/month, start 2027-03-01,
maturity 2027-03-31, grace 7 days (grace end 2027-04-07)."""
from decimal import Decimal

import pytest

from tests.shop import active_contract, on, policy, setup_shop


@pytest.fixture()
def shop(users):
    return setup_shop(users)


def _request(users, cid, day, body):
    return on(users["manager"], day).post(f"/contracts/{cid}/amendments", body)


def _decide(users, req_id, day, decision="APPROVE", who="owner"):
    return on(users[who], day).post(f"/approval-requests/{req_id}/decision", {"decision": decision, "note": "checked"}, idem=None)


def test_rate_reduction_creates_new_version_and_settles_interest(users, shop):
    cid, _, _, _ = active_contract(users, shop)
    body = {"type": "RATE_CHANGE", "changes": {"rate": "0.02"}, "effective_from": "2027-03-11", "reason": "Approved goodwill reduction"}
    assert on(users["officer"], "2027-03-11").post(f"/contracts/{cid}/amendments", body).status_code == 403
    r = _request(users, cid, "2027-03-11", body)
    assert r.status_code == 201, r.text
    req_id = r.json()["approval_request_id"]
    # nothing changes before approval
    assert on(users["cashier"], "2027-03-31").get(f"/contracts/{cid}/quote").json()["total"] == "515.00"
    # the manager cannot approve (contract.amend.approve is OWNER) and cannot approve their own request
    assert _decide(users, req_id, "2027-03-11", who="manager").status_code == 403
    d = _decide(users, req_id, "2027-03-11")
    assert d.status_code == 200 and d.json()["status"] == "EXECUTED", d.text
    assert d.json()["execution_result"]["interest_settled"] == "5.00"      # 500 × 0.03 × 10/30 under version 1
    q = on(users["cashier"], "2027-03-31").get(f"/contracts/{cid}/quote").json()
    # 5.00 posted + 500 × 0.02 × 20/30 = 6.666… → 6.67 under version 2
    assert q["interest_posted"] == "5.00" and Decimal(q["interest_accrued"]) == Decimal("6.67") and q["total"] == "511.67", q
    assert q["terms_version"] == 2
    detail = users["cashier"].get(f"/contracts/{cid}").json()
    assert [(t["version_no"], t["reason"]) for t in detail["terms"]] == [(1, "ORIGINAL"), (2, "AMENDMENT")]
    hist = users["cashier"].get(f"/contracts/{cid}/amendments").json()
    assert hist[0]["status"] == "APPLIED" and hist[0]["new_terms_version"] == 2
    assert hist[0]["before"]["rate"] == "0.03000000" and hist[0]["after"]["rate"] == "0.02"


def test_cost_increase_blocked_unless_policy_permits(users, shop):
    cid, _, _, _ = active_contract(users, shop)
    up = _request(users, cid, "2027-03-11", {"type": "RATE_CHANGE", "changes": {"rate": "0.04"},
                                              "effective_from": "2027-03-11", "reason": "Rate correction"})
    assert up.status_code == 422 and up.json()["rule_id"] == "FR-CTR-011", up.text
    shorter = _request(users, cid, "2027-03-11", {"type": "GRACE_CHANGE", "changes": {"grace_days": 3},
                                                   "effective_from": "2027-03-11", "reason": "Shorter grace"})
    assert shorter.status_code == 422 and shorter.json()["rule_id"] == "FR-CTR-011", shorter.text
    policy(users, "contract.amendment_cost_increase_permitted", True)
    assert _request(users, cid, "2027-03-11", {"type": "RATE_CHANGE", "changes": {"rate": "0.04"},
                                                "effective_from": "2027-03-11", "reason": "Rate correction"}).status_code == 201


def test_grace_extension_moves_grace_end(users, shop):
    cid, _, _, _ = active_contract(users, shop)
    r = _request(users, cid, "2027-03-11", {"type": "GRACE_CHANGE", "changes": {"grace_days": 14},
                                             "effective_from": "2027-03-11", "reason": "Customer hardship"})
    assert r.status_code == 201, r.text
    assert _decide(users, r.json()["approval_request_id"], "2027-03-11").status_code == 200
    q = on(users["cashier"], "2027-04-10").get(f"/contracts/{cid}/quote").json()
    assert q["grace_end_date"] == "2027-04-14" and Decimal(q["overdue_accrued"]) == 0, q
    assert q["interest_posted"] == "5.00" and Decimal(q["interest_accrued"]) == Decimal("15.00"), q   # rate unchanged


def test_item_correction_keeps_before_and_after(users, shop):
    cid, it, _, _ = active_contract(users, shop)
    r = _request(users, cid, "2027-03-05", {"type": "ITEM_CORRECTION", "effective_from": "2027-03-05",
                                             "changes": {"item_id": it["id"], "description": "Gold chain 22k, 12.5 g"},
                                             "reason": "Karat mis-typed at intake"})
    assert r.status_code == 201, r.text
    assert _decide(users, r.json()["approval_request_id"], "2027-03-05").status_code == 200
    assert users["officer"].get(f"/items/{it['id']}").json()["description"] == "Gold chain 22k, 12.5 g"
    hist = users["officer"].get(f"/contracts/{cid}/amendments").json()[0]
    assert hist["before"]["description"] == "Gold chain 24k" and hist["new_terms_version"] is None
    bad = _request(users, cid, "2027-03-05", {"type": "ITEM_CORRECTION", "effective_from": "2027-03-05",
                                               "changes": {"item_id": it["id"], "market_value": "1.00"}, "reason": "x y z"})
    assert bad.status_code == 422


def test_payment_before_amendment_cannot_be_reversed(users, shop):
    cid, _, sess, _ = active_contract(users, shop)
    pay = on(users["cashier"], "2027-03-05").post(f"/contracts/{cid}/payments", {"amount": "20.00", "currency": "USD",
                                                                                 "method": "CASH", "cashier_session_id": sess["id"]})
    assert pay.status_code == 201, pay.text
    early = _request(users, cid, "2027-03-11", {"type": "RATE_CHANGE", "changes": {"rate": "0.02"},
                                                 "effective_from": "2027-03-01", "reason": "Too early"})
    assert early.status_code == 422      # before the last interest settlement (2027-03-05)
    r = _request(users, cid, "2027-03-11", {"type": "RATE_CHANGE", "changes": {"rate": "0.02"},
                                             "effective_from": "2027-03-11", "reason": "Goodwill reduction"})
    assert _decide(users, r.json()["approval_request_id"], "2027-03-11").status_code == 200
    rev = on(users["cashier"], "2027-03-11").post(f"/payments/{pay.json()['payment_id']}/reversal-requests", {"reason": "wrong"})
    assert rev.status_code == 409 and "amendment" in rev.json()["detail"], rev.text


def test_stale_amendment_cannot_execute(users, shop):
    cid, _, sess, _ = active_contract(users, shop)
    r = _request(users, cid, "2027-03-11", {"type": "RATE_CHANGE", "changes": {"rate": "0.02"},
                                             "effective_from": "2027-03-11", "reason": "Goodwill reduction"})
    req_id = r.json()["approval_request_id"]
    # a later payment settles interest past the effective date
    p = on(users["cashier"], "2027-03-15").post(f"/contracts/{cid}/payments", {"amount": "20.00", "currency": "USD",
                                                                               "method": "CASH", "cashier_session_id": sess["id"]})
    assert p.status_code == 201, p.text
    assert _decide(users, req_id, "2027-03-15").status_code == 422
    assert users["owner"].get(f"/contracts/{cid}/amendments").json()[0]["status"] == "PENDING"
    assert _decide(users, req_id, "2027-03-15", decision="REJECT").status_code == 200
    assert users["owner"].get(f"/contracts/{cid}/amendments").json()[0]["status"] == "REJECTED"
    assert users["owner"].get(f"/contracts/{cid}").json()["terms"][-1]["version_no"] == 1
