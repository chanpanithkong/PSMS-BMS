"""Multi-approver rules (FR-CFG-005): number of approvers by request type and amount band."""
import pytest

from tests.shop import customer, item, policy, setup_shop

RULE = [{"request_type": "LOAN_LIMIT", "currency": "USD", "min_amount": "580.00", "approvers": 2}]


@pytest.fixture()
def shop(users):
    return setup_shop(users)


def _loan(users, shop, principal):
    """A submitted loan that needs LOAN_LIMIT approval (LTV above 0.80 on a 700.00 item)."""
    cust = customer(users)
    it = item(users, shop, cust["id"])
    r = users["officer"].post("/contracts", {"customer_id": cust["id"], "item_ids": [it["id"]],
                                             "loan_product_id": shop["product_id"], "principal": principal})
    assert r.status_code == 201, r.text
    s = users["officer"].post(f"/contracts/{r.json()['id']}/submit", {}).json()
    assert s["status"] == "PENDING_APPROVAL", s
    return r.json()["id"], s["approval_request_id"]


def _decide(user, req, decision="APPROVE", note="checked"):
    return user.post(f"/approval-requests/{req}/decision", {"decision": decision, "note": note})


def test_two_distinct_approvers_are_needed_above_the_band(users, shop):
    policy(users, "approval.multi_approver_rules", RULE)
    cid, req = _loan(users, shop, "600.00")
    first = _decide(users["manager"], req)
    assert first.status_code == 200 and first.json()["status"] == "PENDING", first.text
    a = first.json()
    assert a["required_approvals"] == 2 and [x["name"] for x in a["approvals"]] == ["Manager"]
    assert users["officer"].get(f"/contracts/{cid}").json()["status"] == "PENDING_APPROVAL"   # nothing executed yet
    again = _decide(users["manager"], req)
    assert again.status_code == 409 and again.json()["code"] == "ALREADY_APPROVED", again.text
    view = users["manager"].get(f"/approval-requests/{req}").json()
    assert view["can_decide"] is False
    mine = users["manager"].get("/approval-requests", params={"actionable": True}).json()
    assert req not in [x["id"] for x in mine["items"]]
    assert req in [x["id"] for x in users["manager2"].get("/approval-requests", params={"actionable": True}).json()["items"]]
    final = _decide(users["manager2"], req)
    assert final.status_code == 200 and final.json()["status"] == "EXECUTED", final.text
    assert [x["name"] for x in final.json()["approvals"]] == ["Manager", "Manager2"]
    assert final.json()["decided_by_name"] == "Manager2"
    assert users["officer"].get(f"/contracts/{cid}").json()["status"] == "APPROVED"


def test_below_the_band_one_approver_is_enough(users, shop):
    policy(users, "approval.multi_approver_rules", RULE)
    _, req = _loan(users, shop, "570.00")         # LTV 0.81 needs approval, but below the 580.00 band
    assert users["manager"].get(f"/approval-requests/{req}").json()["required_approvals"] == 1
    d = _decide(users["manager"], req)
    assert d.status_code == 200 and d.json()["status"] == "EXECUTED", d.text


def test_any_rejection_ends_a_partly_approved_request(users, shop):
    policy(users, "approval.multi_approver_rules", RULE)
    cid, req = _loan(users, shop, "600.00")
    assert _decide(users["manager"], req).json()["status"] == "PENDING"
    r = _decide(users["owner"], req, "REJECT", "Valuation too optimistic")
    assert r.status_code == 200 and r.json()["status"] == "REJECTED", r.text
    assert users["officer"].get(f"/contracts/{cid}").json()["status"] != "APPROVED"


def test_rule_is_fixed_when_the_request_is_raised(users, shop):
    cid, req = _loan(users, shop, "600.00")                       # raised under the one-approver default
    policy(users, "approval.multi_approver_rules", RULE)
    d = _decide(users["manager"], req)
    assert d.status_code == 200 and d.json()["status"] == "EXECUTED", d.text


def test_invalid_rules_are_refused(users):
    for bad in ([{"request_type": "NOPE", "approvers": 2}], [{"request_type": "LOAN_LIMIT", "approvers": 9}],
                [{"request_type": "LOAN_LIMIT", "min_amount": "10", "approvers": 2}], {"LOAN_LIMIT": 2}):
        r = users["manager"].put("/settings/approval.multi_approver_rules", {"value": bad, "reason": "test"})
        assert r.status_code == 422, (bad, r.text)
