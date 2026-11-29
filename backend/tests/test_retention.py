"""Data retention (NFR-PRIV-004): owner-approved, audited anonymisation of customers past the retention period, only
when every contract is closed; financial and audit records are kept."""
from sqlalchemy import select, text

from app.core.db import SessionLocal
from app.models.customers import Customer, CustomerContact, CustomerIdentification
from app.models.system import OutboundMessage
from app.services import messaging
from app.worker import system_actor
from tests.shop import active_contract, approve, customer, policy, setup_shop

POLICY = {"customer_years_after_last_activity": 10, "message_days": 30}


def _age(table, ids, years=12):
    with SessionLocal() as db:
        db.execute(text(f"UPDATE {table} SET created_at = now() - make_interval(years => :y) WHERE id = ANY(:i)"),
                   {"y": years, "i": list(ids)})
        db.commit()


def test_retention_anonymises_only_eligible_customers_after_owner_approval(users):
    m, owner = users["manager"], users["owner"]
    off = m.get("/retention/preview")
    assert off.status_code == 422 and off.json()["code"] == "POLICY_NOT_CONFIGURED", off.text
    shop = setup_shop(users)
    _cid, _it, _s, busy = active_contract(users, shop)                                  # open contract → kept
    old = customer(users, name="Chan Sophea", phone="098765432", id_number="K987654321")
    recent = customer(users, name="Lim Dara", phone="077111222", id_number="R111222333")
    _age("customers", [old["id"], busy["id"]])
    with SessionLocal() as db:
        actor = system_actor(db)
        msg = messaging.queue(db, channel="SMS", purpose="MATURITY_REMINDER", recipient="098765432", body="Reminder text",
                              branch_id=actor.branch_id, customer_id=old["id"])
        msg.status = "SENT"
        db.commit()
        msg_id = msg.id
    _age("outbound_messages", [msg_id], years=1)
    policy(users, "privacy.retention", POLICY)
    pv = m.get("/retention/preview").json()
    assert pv["customers"] == 1 and pv["messages"] == 1 and pv["sample"][0]["customer_number"] == old["customer_number"]
    r = m.post("/retention/runs", {"reason": "Annual retention run"})
    assert r.status_code == 201, r.text
    with SessionLocal() as db:                                                           # nothing changes before approval
        assert db.get(Customer, old["id"]).anonymised_at is None
    assert m.post(f"/approval-requests/{r.json()['approval_request_id']}/decision",
                  {"decision": "APPROVE", "note": "self"}).status_code == 403                # owner only
    approve(owner, r)
    with SessionLocal() as db:
        c = db.get(Customer, old["id"])
        assert c.anonymised_at is not None and c.full_name_en == f"Anonymised customer {old['customer_number']}"
        assert c.date_of_birth is None and c.address is None
        contacts = db.execute(select(CustomerContact).where(CustomerContact.customer_id == c.id)).scalars().all()
        assert contacts and all(x.value.startswith("removed-") and not x.consent_sms for x in contacts)
        ids = db.execute(select(CustomerIdentification).where(CustomerIdentification.customer_id == c.id)).scalars().all()
        assert ids and all(i.id_last4 == "----" for i in ids)
        assert db.get(Customer, busy["id"]).anonymised_at is None                        # open contract
        assert db.get(Customer, recent["id"]).anonymised_at is None                      # recent activity
        assert db.get(OutboundMessage, msg_id).body.startswith("[removed")
        logged = db.execute(text("SELECT after::text FROM audit_logs WHERE action = 'privacy.anonymise'")).scalars().all()
        assert len(logged) == 1 and "Chan Sophea" not in logged[0] and "098765432" not in logged[0]
    # the profile shows the anonymised record; a second run finds nothing to do
    assert users["officer"].get(f"/customers/{old['id']}").json()["full_name_en"].startswith("Anonymised customer")
    again = m.post("/retention/runs", {"reason": "Again"})
    assert again.status_code == 422 and again.json()["rule_id"] == "NFR-PRIV-004"
