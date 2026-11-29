"""Prepare data for the browser tests that cannot happen in real time (DEVELOPMENT/TEST databases only).

Creates one demo contract that is eligible for forfeiture review today under the demo policy (30 days after grace,
final notice delivered more than 7 days ago, no payment in the last 14 days): it is disbursed 100 days ago through the
real API with back-dated business dates, so every ledger entry, document and audit record is produced by the app.

    APP_ENV=test python -m tests.e2e_setup --creds seed_demo_output.txt --out e2e-fixture.json
"""
import argparse
import json
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

from app.core.config import get_settings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--creds", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if get_settings().app_env != "test":
        sys.exit("Run with APP_ENV=test (back-dated business dates are honoured only in test mode)")
    from app.main import app
    from tests.conftest import Client
    from tests.shop import PNG, on
    import io

    creds = dict(l.split()[:2] for l in Path(a.creds).read_text().splitlines() if l.strip().startswith("demo."))
    u = {}
    for role in ("officer", "manager", "custodian", "cashier"):
        u[role] = Client(app)
        u[role].login(f"demo.{role}", creds[f"demo.{role}"])
    today = date.today()
    start, notice_day = (today - timedelta(days=100)).isoformat(), (today - timedelta(days=20)).isoformat()
    o, m = u["officer"], u["manager"]
    lp = m.get("/loan-products").json()
    products = [p for p in (lp["items"] if isinstance(lp, dict) else lp) if p["status"] == "ACTIVE"]
    cat = next(c for c in m.get("/item-categories").json() if c["is_active"] and c["code"].startswith("GOLD"))
    loc = next(x for x in m.get("/storage-locations").json() if x["is_active"])
    tag = uuid.uuid4().hex[:6].upper()
    cust = o.post("/customers", {"full_name_en": f"E2E Forfeit {tag}", "contacts": [{"type": "MOBILE", "value": f"097{tag[:6].encode().hex()[:6]}", "is_primary": True}],
                                 "identifications": [{"id_type": "NATIONAL_ID", "id_number": f"F{tag}{uuid.uuid4().hex[:6]}", "verified": True,
                                                      "verification_method": "Original sighted"}]})
    assert cust.status_code == 201, cust.text
    attrs = {f["key"]: "22" if f["type"] == "number" else "x" for f in cat.get("attribute_schema", []) if f.get("required")}
    it = o.post("/items", {"customer_id": cust.json()["id"], "category_id": cat["id"], "description": f"E2E forfeiture ring {tag}",
                           "attributes": attrs, "condition_grade": "GOOD", "currency": "USD", "market_value": "500.00",
                           "assessed_value": "400.00", "valuation_basis": "E2E"})
    assert it.status_code == 201, it.text
    iid = it.json()["id"]
    for _ in range(max(1, cat.get("min_photos", 1))):
        p = o.c.post(f"/api/v1/items/{iid}/photos", files={"file": ("p.png", io.BytesIO(PNG), "image/png")},
                     data={"stage": "INTAKE"}, headers=o._headers("POST", None, None))
        assert p.status_code == 201, p.text
    c = o.post("/contracts", {"customer_id": cust.json()["id"], "item_ids": [iid], "loan_product_id": products[0]["id"], "principal": "300.00"})
    assert c.status_code == 201, c.text
    cid = c.json()["id"]
    s = o.post(f"/contracts/{cid}/submit", {})
    assert s.status_code == 200 and s.json()["status"] == "APPROVED", s.text
    act = on(u["cashier"], start).post(f"/contracts/{cid}/activate", {"method": "BANK_TRANSFER", "reference": f"E2E-{tag}"})
    assert act.status_code == 201, act.text
    i = on(u["custodian"], start).post(f"/items/{iid}/intake", {"location_id": loc["id"], "seal_number": f"E2E-{tag}"}, idem=None)
    assert i.status_code == 200, i.text
    n = on(o, notice_day).post(f"/contracts/{cid}/notices", {"notice_type": "FINAL_PRE_FORFEITURE", "delivery_method": "HAND",
                                                             "delivered": True, "delivery_evidence": "E2E signed copy"}, idem=None)
    assert n.status_code == 201, n.text
    info = m.get(f"/contracts/{cid}").json()
    Path(a.out).write_text(json.dumps({"forfeiture_contract_id": cid, "forfeiture_contract_number": info["contract_number"],
                                       "forfeiture_item": it.json()["item_number"]}))
    print("forfeiture contract", info["contract_number"], "status", info["status"])


if __name__ == "__main__":
    main()
