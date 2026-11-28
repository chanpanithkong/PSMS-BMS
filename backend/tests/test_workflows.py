"""End-to-end API workflows on PostgreSQL (SRS §12 critical workflows 1–6) using the illustrative SRS base data:
P = 500.00 USD, start 2027-03-01, 3 % per month (M2 ÷30), 30-day term, grace 7 days, overdue 0.1 %/day."""
import uuid
from decimal import Decimal as D

import pytest

from tests.shop import active_contract, approve, customer, item, on, open_session, policy, setup_shop


@pytest.fixture()
def shop(users):
    return setup_shop(users)


def test_workflow1_disbursement(users, shop):
    cid, it, sess, cust = active_contract(users, shop)
    c = users["cashier"].get(f"/contracts/{cid}").json()
    assert c["status"] == "ACTIVE" and c["contract_number"].startswith("PC-01-2027-") and c["ticket_number"]
    assert c["maturity_date"] == "2027-03-31" and c["grace_end_date"] == "2027-04-07"
    assert c["terms"][0]["version_no"] == 1 and c["terms"][0]["params"]["rate"] == "0.03000000"
    s = users["cashier"].get(f"/cashier-sessions/{sess['id']}").json()
    assert s["summary"]["expected"] == "4500.0000"   # 5000 − 500 disbursed
    item_now = users["custodian"].get(f"/items/{it['id']}").json()
    assert item_now["status"] == "IN_CUSTODY" and item_now["location"]["code"] == "V1"


def test_disbursement_rules(users, shop):
    cust = customer(users)
    it = item(users, shop, cust["id"])
    # LTV 600/700 > 0.80 → approval required; above-threshold principal → approval (BR-ELG-002/003)
    r = users["officer"].post("/contracts", {"customer_id": cust["id"], "item_ids": [it["id"]],
                                             "loan_product_id": shop["product_id"], "principal": "600.00"})
    cid = r.json()["id"]
    s = users["officer"].post(f"/contracts/{cid}/submit", {}).json()
    assert s["status"] == "PENDING_APPROVAL"
    # cashier cannot disburse before approval
    sess = open_session(users["cashier"], shop)
    r = users["cashier"].post(f"/contracts/{cid}/activate", {"method": "CASH", "cashier_session_id": sess["id"]}, idem=True)
    assert r.status_code == 409
    d = users["manager"].post(f"/approval-requests/{s['approval_request_id']}/decision", {"decision": "APPROVE", "note": "ok"})
    assert d.status_code == 200, d.text
    key = str(uuid.uuid4())
    r1 = users["cashier"].post(f"/contracts/{cid}/activate", {"method": "CASH", "cashier_session_id": sess["id"]}, idem=key)
    r2 = users["cashier"].post(f"/contracts/{cid}/activate", {"method": "CASH", "cashier_session_id": sess["id"]}, idem=key)
    assert r1.status_code == 201 and r2.status_code == 201 and r2.headers.get("Idempotent-Replay") == "true"
    assert r1.json() == r2.json()
    r3 = users["cashier"].post(f"/contracts/{cid}/activate", {"method": "BANK_TRANSFER", "reference": "x"}, idem=key)
    assert r3.status_code == 422 and r3.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_blocked_customer_and_unverified_id(users, shop):
    cust = customer(users, name="Blocked Person", phone="099999999", id_number="B999")
    users["manager"].post(f"/customers/{cust['id']}/status", {"status": "BLOCKED", "reason": "fraud alert"})
    it = item(users, shop, cust["id"])
    r = users["officer"].post("/contracts", {"customer_id": cust["id"], "item_ids": [it["id"]],
                                             "loan_product_id": shop["product_id"], "principal": "100.00"})
    assert r.status_code == 422 and r.json()["rule_id"] == "BR-CUS-003"


def test_duplicate_id_blocked(users, shop):
    customer(users)
    r = users["officer"].post("/customers", {"full_name_en": "Other", "contacts": [{"value": "011111111", "is_primary": True}],
                                             "identifications": [{"id_type": "NATIONAL_ID", "id_number": "N123456789"}]})
    assert r.status_code == 409 and r.json()["rule_id"] == "BR-CUS-004"


def test_id_masking(users, shop):
    cust = customer(users)
    p = users["cashier"].get(f"/customers/{cust['id']}").json()
    assert p["identifications"][0]["masked_number"] == "••••6789" and p["address"] in (None, "••••")
    iid = p["identifications"][0]["id"]
    assert users["cashier"].post(f"/customers/{cust['id']}/identifications/{iid}/reveal", {"reason": "check"}).status_code == 403
    r = users["officer"].post(f"/customers/{cust['id']}/identifications/{iid}/reveal", {"reason": "verify at counter"})
    assert r.json()["id_number"] == "N123456789"


def test_workflow2_partial_repayment_e10_e11_and_reversal(users, shop):
    cid, it, sess, _ = active_contract(users, shop)
    cashier = on(users["cashier"], "2027-03-21")
    q = cashier.get(f"/contracts/{cid}/quote").json()
    assert q["interest_accrued"] == "10.00" and q["total"] == "510.00"
    r = cashier.post(f"/contracts/{cid}/payments", {"amount": "100.00", "currency": "USD", "method": "CASH",
                                                    "cashier_session_id": sess["id"]})
    assert r.status_code == 201, r.text
    pay = r.json()
    alloc = {a["component"]: a["amount"] for a in pay["allocations"]}
    assert alloc == {"INTEREST": "10.0000", "PRINCIPAL": "90.0000"}
    assert pay["balances_after"]["PRINCIPAL"] == "410.0000" and pay["interest_paid_to"] == "2027-03-21"
    # E11: redemption on 2027-04-15 → 410 × 0.03 × 25 / 30 = 10.25; overdue 8 days × 0.41 = 3.28
    q = on(users["cashier"], "2027-04-15").get(f"/contracts/{cid}/quote").json()
    assert q["interest_accrued"] == "10.25" and q["overdue_accrued"] == "3.28"
    # reversal: cashier requests, cashier (recorder) cannot approve, manager approves (TST-062)
    rq = on(users["cashier"], "2027-03-21").post(f"/payments/{pay['payment_id']}/reversal-requests", {"reason": "wrong amount"})
    assert rq.status_code == 201, rq.text
    req_id = rq.json()["approval_request_id"]
    assert users["cashier"].post(f"/approval-requests/{req_id}/decision", {"decision": "APPROVE"}).status_code == 403
    d = on(users["manager"], "2027-03-21").post(f"/approval-requests/{req_id}/decision", {"decision": "APPROVE", "note": "ok"}, idem=None)
    assert d.status_code == 200 and d.json()["status"] == "EXECUTED", d.text
    q = on(users["cashier"], "2027-04-15").get(f"/contracts/{cid}/quote").json()
    assert q["interest_accrued"] == "22.50" and q["overdue_accrued"] == "4.00" and q["total"] == "526.50"   # E2 + E12
    p = users["cashier"].get(f"/payments/{pay['payment_id']}").json()
    assert p["status"] == "REVERSED" and all(a["status"] == "CANCELLED" for a in p["allocations"])
    s = users["cashier"].get(f"/cashier-sessions/{sess['id']}").json()
    assert s["summary"]["expected"] == "4500.0000"   # compensating movement in the open session


def test_overpayment_and_duplicate_reference(users, shop):
    cid, _, sess, _ = active_contract(users, shop)
    c = on(users["cashier"], "2027-03-21")
    r = c.post(f"/contracts/{cid}/payments", {"amount": "900.00", "currency": "USD", "method": "CASH", "cashier_session_id": sess["id"]})
    assert r.status_code == 422 and r.json()["rule_id"] == "BR-PAY-004"
    r = c.post(f"/contracts/{cid}/payments", {"amount": "10.00", "currency": "USD", "method": "BANK_TRANSFER"})
    assert r.status_code == 422          # reference required
    ok = c.post(f"/contracts/{cid}/payments", {"amount": "10.00", "currency": "USD", "method": "BANK_TRANSFER", "reference": "TX-1"})
    assert ok.status_code == 201
    dup = c.post(f"/contracts/{cid}/payments", {"amount": "10.00", "currency": "USD", "method": "BANK_TRANSFER", "reference": "TX-1"})
    assert dup.status_code == 409 and dup.json()["code"] == "POSSIBLE_DUPLICATE"
    r = c.post(f"/contracts/{cid}/payments", {"amount": "10.00", "currency": "KHR", "method": "CASH", "cashier_session_id": sess["id"]})
    assert r.status_code == 422 and r.json()["rule_id"] == "BR-PAY-003"


def test_workflow3_renewal_e13(users, shop):
    cid, _, sess, _ = active_contract(users, shop)
    c = on(users["cashier"], "2027-03-31")
    rq = c.get(f"/contracts/{cid}/renewal-quote?method=CASH").json()
    assert rq["amount"] == "17.00" and rq["new_maturity_date"] == "2027-04-30" and rq["eligibility"]["eligible"]
    assert c.post(f"/contracts/{cid}/renewals", {"amount": "16.00", "method": "CASH", "cashier_session_id": sess["id"]}).status_code == 422
    r = c.post(f"/contracts/{cid}/renewals", {"amount": "17.00", "method": "CASH", "cashier_session_id": sess["id"]})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["ticket_number"].endswith("-R1") and out["terms_version"] == 2 and out["new_principal"] == "500.00"
    d = users["cashier"].get(f"/contracts/{cid}").json()
    assert [t["version_no"] for t in d["terms"]] == [1, 2] and d["maturity_date"] == "2027-04-30"
    # E14 with principal reduction on the next maturity
    rq = on(users["cashier"], "2027-04-30").get(f"/contracts/{cid}/renewal-quote?principal_reduction=100.00").json()
    assert rq["amount"] == "117.00" and rq["new_principal"] == "400.00"
    # capitalisation disabled (TST-015)
    r = c.get(f"/contracts/{cid}/renewal-quote?capitalise=true")
    assert r.status_code == 422 and r.json()["rule_id"] == "BR-INT-004"


def test_renewal_after_grace_requires_approval(users, shop):
    cid, _, sess, _ = active_contract(users, shop)
    c = on(users["cashier"], "2027-04-10")
    rq = c.get(f"/contracts/{cid}/renewal-quote?method=CASH").json()
    r = c.post(f"/contracts/{cid}/renewals", {"amount": rq["cash_payable"], "method": "CASH", "cashier_session_id": sess["id"]})
    assert r.status_code == 403 and r.json()["code"] == "APPROVAL_REQUIRED"
    d = users["manager"].post(f"/approval-requests/{r.json()['approval_request_id']}/decision", {"decision": "APPROVE", "note": "ok"})
    assert d.status_code == 200, d.text
    r = c.post(f"/contracts/{cid}/renewals", {"amount": rq["cash_payable"], "method": "CASH", "cashier_session_id": sess["id"]})
    assert r.status_code == 201, r.text


def test_workflow4_redemption_and_release(users, shop):
    cid, it, sess, cust = active_contract(users, shop)
    c = on(users["cashier"], "2027-04-15")
    q = c.get(f"/contracts/{cid}/quote?method=CASH").json()
    assert q["total"] == "526.50"
    assert c.post(f"/contracts/{cid}/redeem", {"amount": "500.00", "currency": "USD", "method": "CASH",
                                               "cashier_session_id": sess["id"]}).json()["rule_id"] == "FR-PAY-001"
    r = c.post(f"/contracts/{cid}/redeem", {"amount": "526.50", "currency": "USD", "method": "CASH", "cashier_session_id": sess["id"]})
    assert r.status_code == 201, r.text
    assert r.json()["contract_status"] == "REDEMPTION_PAID"
    detail = users["cashier"].get(f"/contracts/{cid}").json()
    rel = {"ticket_number": detail["ticket_number"], "recipient_name": "Sok Dara", "recipient_id_type": "NATIONAL_ID",
           "recipient_id_ref": "N123456789", "verification": {"identity_checked": True, "id_matches_record": True},
           "customer_acknowledged": True}
    # cashier cannot release (no permission); custodian with wrong ticket is refused
    assert users["cashier"].post(f"/contracts/{cid}/release", rel, idem=True).status_code == 403
    bad = users["custodian"].post(f"/contracts/{cid}/release", {**rel, "ticket_number": "PT-XX"}, idem=True)
    assert bad.status_code == 422 and bad.json()["rule_id"] == "BR-REL-002"
    ok = users["custodian"].post(f"/contracts/{cid}/release", rel, idem=True)
    assert ok.status_code == 201, ok.text
    assert users["custodian"].get(f"/items/{it['id']}").json()["status"] == "RELEASED"
    h = users["custodian"].get(f"/items/{it['id']}/history").json()
    assert [m["type"] for m in h["movements"]][-1] == "RELEASE" and h["item"]["location"] is None


def test_release_blocked_with_balance(users, shop):
    cid, _, _, _ = active_contract(users, shop)
    d = users["custodian"].get(f"/contracts/{cid}").json()
    r = users["custodian"].post(f"/contracts/{cid}/release", {
        "ticket_number": d["ticket_number"], "recipient_name": "X Y", "recipient_id_type": "NATIONAL_ID",
        "recipient_id_ref": "N123456789", "verification": {"identity_checked": True}}, idem=True)
    assert r.status_code == 422 and r.json()["rule_id"] == "BR-REL-001"


def test_workflow5_cash_reconciliation(users, shop):
    policy(users, "cash.difference_tolerance", {"USD": "1.00"})
    sess = open_session(users["cashier"], shop, amount="1000.00")
    assert users["cashier"].post("/cashier-sessions", {"drawer_id": shop["drawer2_id"], "opening_amount": "1",
                                                       "opening_source": "OTHER"}).status_code == 409   # BR-CSH-001
    r = users["cashier"].post(f"/cashier-sessions/{sess['id']}/close", {"counted_amount": "990.00"}, idem=True)
    assert r.status_code == 422      # explanation required above tolerance
    r = users["cashier"].post(f"/cashier-sessions/{sess['id']}/close", {"counted_amount": "990.00", "explanation": "short"}, idem=True)
    assert r.json()["status"] == "PENDING_APPROVAL"
    req = r.json()["reconciliations"][0]["approval_request_id"]
    assert users["cashier"].post(f"/approval-requests/{req}/decision", {"decision": "APPROVE"}).status_code == 403
    d = users["manager"].post(f"/approval-requests/{req}/decision", {"decision": "APPROVE", "note": "counted twice"})
    assert d.json()["status"] == "EXECUTED"
    s = users["cashier"].get(f"/cashier-sessions/{sess['id']}").json()
    assert s["status"] == "CLOSED" and s["reconciliations"][0]["difference"] == "-10.0000"
    rep = users["accountant"].post("/reports/RPT-12/runs", {"filters": {}}).json()
    assert rep["rows"][0]["difference"] == "-10.0000"


def test_cash_transfer_dual_control(users, shop):
    policy(users, "cash.transfer_threshold", {"USD": "500.00"})
    s1 = open_session(users["cashier"], shop, amount="1000.00")
    s2 = open_session(users["cashier2"], shop, amount="0.00", drawer="drawer2_id")
    t = users["cashier"].post("/cash-transfers", {"from_type": "SESSION", "to_type": "SESSION", "amount": "200.00",
                                                  "currency": "USD", "from_session_id": s1["id"], "to_session_id": s2["id"]}, idem=True)
    assert t.status_code == 201 and t.json()["status"] == "PENDING"
    assert users["cashier"].post(f"/cash-transfers/{t.json()['id']}/confirm", idem=True).status_code == 403
    assert users["cashier2"].post(f"/cash-transfers/{t.json()['id']}/confirm", idem=True).json()["status"] == "CONFIRMED"
    assert users["cashier2"].get(f"/cashier-sessions/{s2['id']}").json()["summary"]["expected"] == "200.0000"


def test_workflow6_forfeiture_and_disposal(users, shop):
    cid, it, sess, _ = active_contract(users, shop)
    m = on(users["manager"], "2027-05-20")
    r = m.post(f"/contracts/{cid}/forfeiture-reviews", {"legal_check_reference": "LEGAL-1"}, idem=None)
    assert r.status_code == 422 and r.json()["rule_id"] == "POLICY_NOT_CONFIGURED"   # disabled until policy approved
    policy(users, "forfeiture.policy", {"days_after_grace": 30, "required_notice_types": ["FINAL_PRE_FORFEITURE"],
                                        "waiting_period_days": 7, "legal_check_required": True})
    policy(users, "disposal.methods", ["AUCTION", "RETAIL_SALE"])
    r = m.post(f"/contracts/{cid}/forfeiture-reviews", {"legal_check_reference": "LEGAL-1"}, idem=None)
    assert r.status_code == 422 and "Notice" in r.json()["detail"]                    # BR-FOR-002
    n = on(users["officer"], "2027-05-01").post(f"/contracts/{cid}/notices", {"notice_type": "FINAL_PRE_FORFEITURE",
                                                                             "delivery_method": "HAND", "delivered": True,
                                                                             "delivery_evidence": "signed copy"}, idem=None)
    assert n.status_code == 201, n.text
    # BR-FOR-003: a payment during review cancels it
    r = m.post(f"/contracts/{cid}/forfeiture-reviews", {"legal_check_reference": "LEGAL-1"}, idem=None)
    assert r.status_code == 201, r.text
    pay = on(users["cashier"], "2027-05-20").post(f"/contracts/{cid}/payments", {"amount": "5.00", "currency": "USD",
                                                                                 "method": "CASH", "cashier_session_id": sess["id"]})
    assert pay.status_code == 201, pay.text
    assert users["manager"].get(f"/contracts/{cid}").json()["status"] == "ACTIVE"
    # new review (payment exclusion not configured) → owner approval
    m2 = on(users["manager"], "2027-05-21")
    r = m2.post(f"/contracts/{cid}/forfeiture-reviews", {"legal_check_reference": "LEGAL-2"}, idem=None)
    assert r.status_code == 201, r.text
    req = r.json()["approval_request_id"]
    assert on(users["manager2"], "2027-05-21").post(f"/approval-requests/{req}/decision", {"decision": "APPROVE"}, idem=None).status_code == 403
    d = on(users["owner"], "2027-05-21").post(f"/approval-requests/{req}/decision", {"decision": "APPROVE", "note": "ok"}, idem=None)
    assert d.status_code == 200, d.text
    out = d.json()["execution_result"]["outstanding"]
    assert users["manager"].get(f"/items/{it['id']}").json()["status"] == "FORFEITED"
    # disposal: request → owner approval → record with proceeds in a cashier session
    dr = users["manager"].post(f"/items/{it['id']}/disposal-requests", {"method": "AUCTION", "minimum_price": "600.00",
                                                                        "valuation_basis": "Gold spot", "reason": "auction"})
    assert dr.status_code == 201, dr.text
    approve(users["owner"], dr)
    low = on(users["cashier"], "2027-05-25").post(f"/items/{it['id']}/disposals", {"sale_price": "550.00", "proceeds_method": "CASH",
                                                                                   "cashier_session_id": sess["id"]})
    assert low.status_code == 422 and low.json()["rule_id"] == "BR-DSP-001"
    ok = on(users["cashier"], "2027-05-25").post(f"/items/{it['id']}/disposals", {"sale_price": "700.00", "costs": "20.00",
                                                                                  "proceeds_method": "CASH",
                                                                                  "cashier_session_id": sess["id"]})
    assert ok.status_code == 201, ok.text
    res = ok.json()
    assert D(res["surplus_deficit"]) == D("680.00") - D(out["total"]) and res["surplus_handling"] == "PENDING_POLICY"
    assert users["manager"].get(f"/items/{it['id']}").json()["status"] == "DISPOSED"


def test_reports_and_dashboard(users, shop):
    cid, _, sess, _ = active_contract(users, shop)
    on(users["cashier"], "2027-03-21").post(f"/contracts/{cid}/payments", {"amount": "100.00", "currency": "USD",
                                                                           "method": "CASH", "cashier_session_id": sess["id"]})
    cat = [r["code"] for r in users["accountant"].get("/reports").json()]
    assert "RPT-05" in cat and "RPT-13" not in [r["code"] for r in users["officer"].get("/reports").json()]
    assert users["officer"].post("/reports/RPT-05/runs", {"filters": {}}).status_code == 403
    rep = users["accountant"].post("/reports/RPT-05/runs", {"filters": {"date_from": "2027-03-21", "date_to": "2027-03-21"}}).json()
    assert rep["rows"][0]["interest"] == "10.0000" and rep["rows"][0]["principal"] == "90.0000"
    inc = users["accountant"].post("/reports/RPT-06/runs", {"filters": {"date_from": "2027-03-01", "date_to": "2027-03-31"}}).json()
    assert inc["rows"][0]["net_income"] == "10.0000"
    x = users["accountant"].c.post("/api/v1/reports/RPT-05/runs", json={"filters": {}, "format": "xlsx"},
                                   headers=users["accountant"]._headers("POST", None, None))
    assert x.status_code == 200 and x.content[:2] == b"PK"
    rec = users["accountant"].post("/reports/FIN-07/runs", {"filters": {"date_from": "2027-03-01", "date_to": "2027-03-31"}}).json()
    assert rec["rows"][0]["difference"] == "0.0000" and rec["rows"][0]["closing"] == "410.0000"
    dash = users["owner"].get("/dashboard").json()
    assert any(i["key"] == "active_contracts" and i["value"] == 1 for i in dash["indicators"])
    assert users["auditor"].get(f"/audit-logs?contract_id={cid}").json()["total"] > 0


def test_immutability_triggers(users, shop):
    active_contract(users, shop)
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from app.core.db import engine
    with pytest.raises(DBAPIError):
        with engine.begin() as conn:
            conn.execute(text("UPDATE loan_charges SET amount = amount + 1"))
    with pytest.raises(DBAPIError):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM audit_logs"))
