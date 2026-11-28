"""Branch-level access (FR-AUTH-011): staff of one branch cannot read or act on another branch's records.

The release runs a single branch, so a second branch is created directly in the database and users are moved into
it. Every GET endpoint of the API is then called by an owner of branch B, with branch A's record ids substituted into
path parameters; no response may reveal a branch A record.
"""
import re
import uuid

import pytest
from sqlalchemy import text

from tests.conftest import PW
from tests.shop import active_contract, customer, item, on, setup_shop

DAY = "2027-03-21"


@pytest.fixture()
def shop(users):
    return setup_shop(users)


def _branch_b_user(users, new_client, username, roles):
    from app.core.db import engine
    r = users["admin"].post("/users", {"username": username, "display_name": username, "roles": roles,
                                       "temporary_password": "Temp-Password-123!", "reason": "branch B"})
    assert r.status_code == 201, r.text
    with engine.begin() as conn:
        bid = conn.execute(text("SELECT id FROM branches WHERE code = 'B2'")).scalar()
        if bid is None:
            bid = uuid.uuid4()
            conn.execute(text("INSERT INTO branches (id, code, name_en, timezone, default_currency, is_active) "
                              "VALUES (:id, 'B2', 'Second Branch', 'Asia/Phnom_Penh', 'USD', true)"), {"id": bid})
        conn.execute(text("UPDATE users SET branch_id = :b WHERE username = :u"), {"b": bid, "u": username})
    c = new_client()
    c.login(username, "Temp-Password-123!")
    assert c.post("/auth/password/change", {"current_password": "Temp-Password-123!", "new_password": PW}).status_code == 204
    return c


@pytest.fixture()
def branch_a(users, shop):
    """Records of every main kind in branch A."""
    cid, it, sess, cust = active_contract(users, shop)
    pay = on(users["cashier"], DAY).post(f"/contracts/{cid}/payments", {"amount": "20.00", "currency": "USD", "method": "CASH",
                                                                       "cashier_session_id": sess["id"]})
    assert pay.status_code == 201, pay.text
    c2 = customer(users, name="Chan Vibol", phone="098765432", id_number="N987654321")
    it2 = item(users, shop, c2["id"])
    r = users["officer"].post("/contracts", {"customer_id": c2["id"], "item_ids": [it2["id"]],
                                             "loan_product_id": shop["product_id"], "principal": "600.00"})
    pending = users["officer"].post(f"/contracts/{r.json()['id']}/submit", {}).json()
    assert pending["status"] == "PENDING_APPROVAL", pending
    contract = users["officer"].get(f"/contracts/{cid}").json()
    ids = {"contract_id": cid, "customer_id": cust["id"], "item_id": it["id"], "payment_id": pay.json()["payment_id"],
           "session_id": sess["id"], "request_id": pending["approval_request_id"], "drawer_id": shop["drawer_id"],
           "pending_contract_id": r.json()["id"]}
    # strings that identify branch A records in any response body
    markers = {v for v in ids.values()} | {"Sok Dara", "Chan Vibol", contract.get("contract_number") or "",
                                           pay.json().get("receipt_number") or "", sess["session_number"]}
    return ids, {m for m in markers if m}


PARAM_IDS = {"contract_id": "contract_id", "customer_id": "customer_id", "item_id": "item_id", "payment_id": "payment_id",
             "session_id": "session_id", "request_id": "request_id", "approval_id": "request_id", "drawer_id": "drawer_id"}
SKIP = re.compile(r"/(auth|health|settings|loan-products|item-categories|permissions|roles|templates|me)\b")


def test_every_read_endpoint_hides_other_branch_records(app, users, new_client, branch_a):
    ids, markers = branch_a
    b = _branch_b_user(users, new_client, "b_owner", ["OWNER"])
    leaks, checked = [], 0
    for path, ops in app.openapi()["paths"].items():
        if "get" not in ops or not path.startswith("/api/v1") or SKIP.search(path):
            continue
        params = re.findall(r"{(\w+)}", path)
        if any(p not in PARAM_IDS for p in params):
            continue
        url = path[len("/api/v1"):]
        for p in params:
            url = url.replace("{" + p + "}", ids[PARAM_IDS[p]])
        r = on(b, DAY).get(url)
        checked += 1
        if params and r.status_code == 200:
            leaks.append(f"{url} → 200")
            continue
        found = [m for m in markers if m in r.text]
        if r.status_code < 300 and found:
            leaks.append(f"{url} reveals {found}")
    for url in ("/users", "/auth/sessions"):             # staff accounts of branch A
        r = b.get(url)
        if r.status_code == 200 and '"cashier2"' in r.text:
            leaks.append(f"{url} reveals branch A users")
    assert checked > 30, checked
    assert not leaks, "\n".join(leaks)


def test_writes_on_other_branch_records_are_refused(users, new_client, branch_a):
    ids, _ = branch_a
    owner = _branch_b_user(users, new_client, "b_owner", ["OWNER"])
    cashier = _branch_b_user(users, new_client, "b_cashier", ["CASHIER"])
    r = on(owner, DAY).post(f"/approval-requests/{ids['request_id']}/decision", {"decision": "APPROVE", "note": "x"}, idem=None)
    assert r.status_code == 404, r.text
    r = on(cashier, DAY).post("/cashier-sessions", {"drawer_id": ids["drawer_id"], "opening_amount": "10.00",
                                                     "opening_source": "VAULT_TRANSFER"})
    assert r.status_code in (404, 422), r.text
    r = on(cashier, DAY).post(f"/contracts/{ids['contract_id']}/payments", {"amount": "5.00", "currency": "USD",
                                                                           "method": "BANK_TRANSFER", "reference": "B-1"})
    assert r.status_code == 404, r.text
    manager = _branch_b_user(users, new_client, "b_manager", ["MANAGER"])
    r = on(manager, DAY).post(f"/contracts/{ids['pending_contract_id']}/cancel", {"reason": "not mine"})
    assert r.status_code == 404, r.text
    # and branch A data is untouched
    assert users["manager"].get(f"/approval-requests/{ids['request_id']}").json()["status"] == "PENDING"
