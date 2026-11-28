"""Test helpers: configure an illustrative shop through the real API (policy approvals included)."""
import io

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def on(client, day):
    """Return a lightweight proxy that sends the test business-date header."""
    class P:
        def get(self, url, **kw):
            return client.c.get("/api/v1" + url, headers={"X-Test-Business-Date": day}, **kw)

        def post(self, url, json=None, idem=True):
            h = client._headers("POST", idem, {"X-Test-Business-Date": day})
            return client.c.post("/api/v1" + url, json=json, headers=h)
    return P()


def approve(owner, r):
    assert r.status_code in (200, 201), r.text
    req = r.json()["approval_request_id"]
    d = owner.post(f"/approval-requests/{req}/decision", {"decision": "APPROVE", "note": "test"})
    assert d.status_code == 200, d.text
    return d.json()


def policy(users, key, value):
    approve(users["owner"], users["manager"].put(f"/settings/{key}", {"value": value, "reason": "test setup"}))


PRODUCT = {
    "code": "M2TEST", "name": "Illustrative 3 % per month", "currency": "USD", "interest_method": "M2", "rate": "0.03",
    "rate_unit": "PER_MONTH", "day_count_basis": "DIV_30", "min_charge_days": 0, "term_length": 30, "term_unit": "DAYS",
    "maturity_adjustment": "NONE", "grace_days": 7, "interest_accrual_end": "NONE",
    "overdue_rule": {"type": "DAILY_PERCENT_PRINCIPAL", "rate": "0.001"}, "early_redemption_rule": "INTEREST_TO_DATE",
    "renewal_rule": {"required_components": ["INTEREST", "FEE", "OVERDUE"], "new_term_basis": "RENEWAL_DATE",
                     "max_renewals": 3, "principal_reduction_allowed": True, "post_grace_requires_approval": True},
    "allocation_order": ["FEE", "OVERDUE", "INTEREST", "PRINCIPAL"], "rounding_mode": "HALF_UP",
    "min_principal": "10.00", "max_principal": "10000.00", "max_ltv": "0.80", "partial_payment_allowed": True,
    "charges_only_payment_allowed": True, "overpayment_credit_allowed": False,
    "fees": [{"fee_code": "RENEWAL", "name": "Renewal fee", "trigger": "RENEWAL", "calc_type": "FIXED", "value": "2.00"}],
}


def setup_shop(users, product=None, threshold="1000.00"):
    policy(users, "calc.enabled_methods", ["M1", "M2", "M3", "M4"])
    policy(users, "currency.enabled", ["USD", "KHR"])
    policy(users, "payment.methods", ["CASH", "BANK_TRANSFER"])
    policy(users, "customer.accepted_id_types", ["NATIONAL_ID", "PASSPORT"])
    policy(users, "customer.id_verification_required", True)
    policy(users, "approval.loan_threshold", {"USD": threshold})
    m = users["manager"]
    r = m.post("/loan-products", product or PRODUCT)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    approve(users["owner"], m.post(f"/loan-products/{pid}/submit", {"reason": "test product"}))
    cat = m.post("/item-categories", {"code": "GOLD", "name_en": "Gold", "min_photos": 1, "attribute_schema": [
        {"key": "karat", "label": "Karat", "type": "number", "required": True},
        {"key": "weight_g", "label": "Weight", "type": "number", "required": True, "unit": "g"}]})
    assert cat.status_code == 201, cat.text
    loc = m.post("/storage-locations", {"code": "V1", "name": "Vault 1", "type": "VAULT"})
    assert loc.status_code == 201, loc.text
    dr = users["admin"].post("/cash-drawers", {"code": "D1", "name": "Drawer 1", "currency": "USD"})
    assert dr.status_code == 201, dr.text
    dr2 = users["admin"].post("/cash-drawers", {"code": "D2", "name": "Drawer 2", "currency": "USD"})
    return {"product_id": pid, "category_id": cat.json()["id"], "location_id": loc.json()["id"],
            "drawer_id": dr.json()["id"], "drawer2_id": dr2.json()["id"]}


def customer(users, name="Sok Dara", phone="012345678", id_number="N123456789"):
    r = users["officer"].post("/customers", {
        "full_name_en": name, "contacts": [{"type": "MOBILE", "value": phone, "is_primary": True}],
        "identifications": [{"id_type": "NATIONAL_ID", "id_number": id_number, "verified": True,
                             "verification_method": "Original sighted"}]})
    assert r.status_code == 201, r.text
    return r.json()


def item(users, shop, cust_id, assessed="700.00"):
    r = users["officer"].post("/items", {
        "customer_id": cust_id, "category_id": shop["category_id"], "description": "Gold chain 24k",
        "attributes": {"karat": "24", "weight_g": "12.5"}, "condition_grade": "GOOD", "currency": "USD",
        "market_value": "900.00", "assessed_value": assessed, "valuation_basis": "12.5 g × reference price"})
    assert r.status_code == 201, r.text
    it = r.json()
    p = users["officer"].c.post(f"/api/v1/items/{it['id']}/photos", files={"file": ("p.png", io.BytesIO(PNG), "image/png")},
                                data={"stage": "INTAKE"}, headers=users["officer"]._headers("POST", None, None))
    assert p.status_code == 201, p.text
    return it


def open_session(cashier, shop, amount="5000.00", drawer="drawer_id", day=None):
    r = (on(cashier, day) if day else cashier).post("/cashier-sessions", {"drawer_id": shop[drawer], "opening_amount": amount,
                                                                         "opening_source": "VAULT_TRANSFER"}, **({"idem": None} if day else {}))
    assert r.status_code == 201, r.text
    return r.json()


def active_contract(users, shop, day="2027-03-01", principal="500.00"):
    cust = customer(users)
    it = item(users, shop, cust["id"])
    r = users["officer"].post("/contracts", {"customer_id": cust["id"], "item_ids": [it["id"]],
                                             "loan_product_id": shop["product_id"], "principal": principal})
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    s = users["officer"].post(f"/contracts/{cid}/submit", {})
    assert s.status_code == 200, s.text
    assert s.json()["status"] == "APPROVED", s.json()
    sess = open_session(users["cashier"], shop, day=day)
    a = on(users["cashier"], day).post(f"/contracts/{cid}/activate", {"method": "CASH", "cashier_session_id": sess["id"]})
    assert a.status_code == 201, a.text
    i = users["custodian"].post(f"/items/{it['id']}/intake", {"location_id": shop["location_id"], "seal_number": "S-1"})
    assert i.status_code == 200, i.text
    return cid, it, sess, cust
