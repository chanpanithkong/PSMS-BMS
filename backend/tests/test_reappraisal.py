"""Re-appraisal on renewal (FR-REN-007): new values recorded without altering the original appraisal."""
import pytest

from tests.shop import active_contract, on, policy, setup_shop

DAY = "2027-03-25"


@pytest.fixture()
def shop(users):
    return setup_shop(users)


def _reappraise(user, cid, item_id, assessed, market="800.00", day=DAY):
    return on(user, day).post(f"/contracts/{cid}/items/{item_id}/reappraisals",
                              {"condition_grade": "GOOD", "market_value": market, "assessed_value": assessed,
                               "valuation_basis": "12.5 g × today's reference price"}, idem=None)


def _quote(user, cid):
    return on(user, DAY).get(f"/contracts/{cid}/renewal-quote").json()


def test_reappraisal_is_recorded_without_changing_the_original(users, shop):
    cid, it, _, _ = active_contract(users, shop)
    q = _quote(users["officer"], cid)
    assert q["eligibility"]["eligible"] and q["items"][0]["reappraisal"] is None and q["items"][0]["pledge_value"].startswith("700")
    r = _reappraise(users["officer"], cid, it["id"], "650.00")
    assert r.status_code == 201, r.text
    q = _quote(users["officer"], cid)
    assert q["items"][0]["reappraisal"]["assessed_value"].startswith("650") and q["items"][0]["reappraisal"]["business_date"] == DAY
    assert not [a for a in q["eligibility"]["approval_required"] if a["rule_id"] == "FR-REN-007"]     # 500 / 650 within 0.80
    assert users["officer"].get(f"/items/{it['id']}").json()["assessed_value"].startswith("700")         # original untouched
    assert q["new_principal"].startswith("500")                                                          # no top-up (AC1)


def test_lower_value_needs_approval_to_renew(users, shop):
    cid, it, _, _ = active_contract(users, shop)
    assert _reappraise(users["officer"], cid, it["id"], "600.00").status_code == 201                    # 500 / 600 = 0.83
    approval = _quote(users["officer"], cid)["eligibility"]["approval_required"]
    assert any(a["rule_id"] == "FR-REN-007" and "loan-to-value" in a["message"] for a in approval), approval


def test_policy_can_require_reappraisal_before_renewal(users, shop):
    policy(users, "renewal.reappraisal_required", True)
    cid, it, sess, _ = active_contract(users, shop)
    q = _quote(users["cashier"], cid)
    assert not q["eligibility"]["eligible"] and q["eligibility"]["reappraisal_required"]
    assert any(f["rule_id"] == "FR-REN-007" for f in q["eligibility"]["failing"])
    r = on(users["cashier"], DAY).post(f"/contracts/{cid}/renewals", {"amount": q["amount"], "method": "CASH",
                                                                       "cashier_session_id": sess["id"]})
    assert r.status_code in (409, 422), r.text
    assert _reappraise(users["officer"], cid, it["id"], "700.00", market="900.00").status_code == 201
    assert _quote(users["cashier"], cid)["eligibility"]["eligible"]


def test_invalid_reappraisals_are_refused(users, shop):
    cid, it, _, _ = active_contract(users, shop)
    assert _reappraise(users["officer"], cid, it["id"], "900.00", market="800.00").status_code == 422   # above market
    assert _reappraise(users["officer"], cid, "00000000-0000-0000-0000-000000000001", "600.00").status_code == 404
    assert _reappraise(users["cashier"], cid, it["id"], "600.00").status_code == 403
