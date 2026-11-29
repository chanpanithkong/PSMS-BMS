"""Outgoing email/SMS (FR-DOC-009), self-service password reset (FR-AUTH-004) and customer maturity reminders
(FR-MAT-003): queued with the event, sent by the worker, consent-checked, logged, retried and scrubbed."""
import re
import smtplib
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.documents import service as doc_svc
from app.models.system import Notification, OutboundMessage
from app.services import collections, messaging
from app.worker import system_actor
from tests.conftest import PW
from tests.shop import active_contract, policy, setup_shop

NEW_PW = "Brand-new-passphrase-42"


@pytest.fixture
def email_on(monkeypatch, tmp_path):
    s = get_settings()
    monkeypatch.setattr(s, "email_backend", "file")
    monkeypatch.setattr(s, "sms_backend", "file")
    monkeypatch.setattr(s, "public_base_url", "https://psms.example.test")
    monkeypatch.setattr(s, "message_file_dir", str(tmp_path))
    return tmp_path


def _messages(**where):
    with SessionLocal() as db:
        q = select(OutboundMessage).order_by(OutboundMessage.created_at)
        for k, v in where.items():
            q = q.where(getattr(OutboundMessage, k) == v)
        return db.execute(q).scalars().all()


def _set_email(username, email):
    with SessionLocal() as db:
        db.execute(text("UPDATE users SET email = :e WHERE username = :u"), {"e": email, "u": username})
        db.commit()


def _deliver():
    with SessionLocal() as db:
        n = messaging.deliver_pending(db)
        db.commit()
        return n


def test_reset_is_not_offered_without_email(users, new_client):
    c = new_client()
    assert c.get("/auth/password-reset").json()["available"] is False
    r = c.post("/auth/password-reset/request", {"identifier": "cashier"})
    assert r.status_code == 202 and not _messages(purpose="PASSWORD_RESET")


def test_reset_link_is_single_use_time_limited_and_signs_out_everywhere(users, new_client, email_on):
    _set_email("cashier", "cashier@example.test")
    c = new_client()
    assert c.get("/auth/password-reset").json() == {"available": True, "link_minutes": 30}
    same = [c.post("/auth/password-reset/request", {"identifier": x}) for x in ("cashier", "nobody-here", "CASHIER@example.test")]
    assert {r.status_code for r in same} == {202} and len({r.text for r in same}) == 1     # no account enumeration
    sent = _messages(purpose="PASSWORD_RESET")
    assert len(sent) == 2 and sent[0].recipient == "cashier@example.test"
    first = re.search(r"token=([\w-]+)", sent[0].body).group(1)
    token = re.search(r"token=([\w-]+)", sent[1].body).group(1)
    assert c.post("/auth/password-reset/confirm", {"token": first, "new_password": NEW_PW}).status_code == 400  # replaced
    weak = c.post("/auth/password-reset/confirm", {"token": token, "new_password": "short"})
    assert weak.status_code == 422, weak.text
    ok = c.post("/auth/password-reset/confirm", {"token": token, "new_password": NEW_PW})
    assert ok.status_code == 204, ok.text
    assert users["cashier"].get("/auth/me").status_code == 401                              # other sessions revoked
    again = c.post("/auth/password-reset/confirm", {"token": token, "new_password": NEW_PW + "x"})
    assert again.status_code == 400 and again.json()["rule_id"] == "FR-AUTH-004"           # single use
    d = new_client()
    assert "username" in d.post("/auth/login", {"username": "cashier", "password": NEW_PW}).json()
    # an expired link is refused
    d.post("/auth/password-reset/request", {"identifier": "cashier"})
    late = re.search(r"token=([\w-]+)", _messages(purpose="PASSWORD_RESET")[-1].body).group(1)
    with SessionLocal() as db:
        db.execute(text("UPDATE password_reset_tokens SET expires_at = now() - interval '1 minute' WHERE used_at IS NULL"))
        db.commit()
    assert d.post("/auth/password-reset/confirm", {"token": late, "new_password": "Another-passphrase-77"}).status_code == 400
    # the link is not kept once sent, and the log never shows it
    assert _deliver() >= 1
    assert all("token=" not in m.body for m in _messages(purpose="PASSWORD_RESET", status="SENT"))
    listed = users["manager"].get("/messages", params={"purpose": "PASSWORD_RESET"}).json()["items"]
    assert listed and all("token=" not in m["body"] for m in listed)
    actions = [a["action"] for a in users["owner"].get("/audit-logs", params={"action": "auth.password_reset"}).json()["items"]]
    assert "auth.password_reset.request" in actions and "auth.password_reset.confirm" in actions


def test_smtp_delivery_retries_and_reports_failure(users, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "email_backend", "smtp")
    monkeypatch.setattr(s, "smtp_host", "mail.example.test")
    monkeypatch.setattr(s, "smtp_security", "none")
    sent = []

    class FakeSMTP:
        fail = False

        def __init__(self, host, port, timeout=None):
            if FakeSMTP.fail:
                raise OSError("connection refused")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def send_message(self, msg):
            sent.append(msg)

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    with SessionLocal() as db:
        branch = system_actor(db).branch_id
        messaging.queue(db, channel="EMAIL", purpose="DOCUMENT", recipient="a@example.test", subject="Hi", body="Body",
                        branch_id=branch)
        db.commit()
    assert _deliver() == 1 and sent[0]["To"] == "a@example.test" and sent[0]["Subject"] == "Hi"
    FakeSMTP.fail = True
    with SessionLocal() as db:
        m = messaging.queue(db, channel="EMAIL", purpose="DOCUMENT", recipient="b@example.test", body="B", branch_id=branch)
        for _ in range(get_settings().message_max_attempts):
            m.run_after = datetime.now(timezone.utc) - timedelta(seconds=1)
            messaging.deliver(db, m)
        db.commit()
        assert m.status == "FAILED" and "connection refused" in m.last_error
        assert db.execute(select(Notification).where(Notification.dedupe_key == f"msgfail:{m.id}")).first()


def _consent(cust_id, sms=True, email=None):
    with SessionLocal() as db:
        db.execute(text("UPDATE customer_contacts SET consent_sms = :s WHERE customer_id = :c"), {"s": sms, "c": cust_id})
        if email:
            db.execute(text("INSERT INTO customer_contacts (id, customer_id, type, value, value_normalised, is_primary, "
                            "consent_sms, consent_email) VALUES (:i, :c, 'EMAIL', :v, :v, false, false, true)"),
                       {"i": uuid.uuid4(), "c": cust_id, "v": email})
        db.commit()


def _evaluate(day):
    with SessionLocal() as db:
        actor = system_actor(db)
        out = collections.daily_evaluation(db, actor, actor.branch_id, day, "MANUAL")
        db.commit()
        return out


def test_reminders_go_only_to_consenting_customers_and_staff_get_a_task_otherwise(users, email_on):
    shop = setup_shop(users)
    cid, _it, _s, cust = active_contract(users, shop)                       # matures 2027-03-31
    assert _evaluate(date(2027, 3, 28))["counts"].get("reminders_queued") is None   # policy not configured: nothing
    policy(users, "notify.customer_reminders", {"days_before": [3], "at_maturity": True, "channels": ["SMS", "EMAIL"]})
    counts = _evaluate(date(2027, 3, 28))["counts"]
    assert counts["reminders_queued"] == 0 and counts["reminder_tasks"] == 1        # no consent → staff call task
    with SessionLocal() as db:
        assert db.execute(select(Notification).where(Notification.dedupe_key.like(f"remindtask:{cid}:%"))).first()
    _consent(cust["id"], sms=True, email="sok@example.test")
    counts = _evaluate(date(2027, 3, 31))["counts"]
    assert counts["reminders_queued"] == 2                                            # SMS and email on maturity day
    again = _evaluate(date(2027, 3, 31))["counts"]
    assert again["reminders_queued"] == 0                                             # idempotent
    msgs = _messages(purpose="MATURITY_REMINDER")
    assert {m.channel for m in msgs} == {"SMS", "EMAIL"} and all("matures today" in m.body for m in msgs)
    assert _deliver() == 2 and len(list(email_on.iterdir())) == 2
    log = users["manager"].get("/messages", params={"contract_id": cid}).json()
    assert log["total"] == 2 and {m["status"] for m in log["items"]} == {"SENT"} and log["channels"] == {"EMAIL": True, "SMS": True}


def test_documents_are_emailed_only_with_consent(users, email_on, monkeypatch):
    shop = setup_shop(users)
    cid, _it, _s, cust = active_contract(users, shop)
    monkeypatch.setattr(doc_svc, "render_pdf", lambda html: b"%PDF-1.4 receipt")
    with SessionLocal() as db:
        uid = db.execute(text("SELECT id FROM users WHERE username = 'cashier'")).scalar_one()
        docs = doc_svc.contract_docs(db, system_actor(db, str(uid)), cid)
        db.commit()
        doc_id = str(docs[0].id)
    refused = users["cashier"].post(f"/documents/{doc_id}/send", {"channel": "EMAIL"})
    assert refused.status_code == 422 and refused.json()["rule_id"] == "FR-DOC-009"
    _consent(cust["id"], sms=False, email="sok@example.test")
    ok = users["cashier"].post(f"/documents/{doc_id}/send", {"channel": "EMAIL"})
    assert ok.status_code == 202 and ok.json()["has_attachment"] and ok.json()["recipient"] == "sok@example.test", ok.text
    assert _deliver() == 1
    eml = next(email_on.glob("*.eml")).read_bytes()
    assert b"%PDF-1.4 receipt" in eml or b"JVBERi0xLjQgcmVjZWlwdA" in eml               # attachment (base64)
    assert users["custodian"].post(f"/documents/{doc_id}/send", {"channel": "EMAIL"}).status_code == 403
