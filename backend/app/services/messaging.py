"""Outgoing email and SMS (FR-DOC-009, FR-MAT-003, FR-AUTH-004).

Messages are queued in the same transaction as the event that causes them and sent later by the worker, so a slow or
failing provider never blocks a payment or a sign-in. Each channel is switched by configuration (EMAIL_BACKEND,
SMS_BACKEND): "none" (off), a real provider ("smtp" for email, "webhook" for an SMS gateway that accepts a JSON POST)
or "file" (each message written to MESSAGE_FILE_DIR — development and demos). Only the standard library is used.

Customers are messaged only on a contact with recorded consent for that channel (FR-MAT-003 AC1).
"""
import json
import logging
import smtplib
import ssl
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.customers import CustomerContact
from app.models.system import OutboundMessage

log = logging.getLogger("psms.messaging")
CHANNELS = ("EMAIL", "SMS")


def enabled(channel: str) -> bool:
    s = get_settings()
    backend = s.email_backend if channel == "EMAIL" else s.sms_backend
    return (backend or "none").lower() != "none"


def customer_contact(db: Session, customer_id: uuid.UUID, channel: str) -> CustomerContact | None:
    """The customer's current contact for the channel that carries consent; primary first."""
    types = ("EMAIL",) if channel == "EMAIL" else ("MOBILE", "PHONE")
    consent = CustomerContact.consent_email if channel == "EMAIL" else CustomerContact.consent_sms
    return db.execute(select(CustomerContact).where(CustomerContact.customer_id == customer_id,
                                                    CustomerContact.type.in_(types), consent.is_(True),
                                                    CustomerContact.valid_to.is_(None))
                      .order_by(CustomerContact.is_primary.desc(), CustomerContact.created_at)).scalars().first()


def queue(db: Session, *, channel: str, purpose: str, recipient: str, body: str, subject: str | None = None,
          language: str = "en", branch_id=None, customer_id=None, user_id=None, contract_id=None, document_id=None,
          attachment_file_id=None, dedupe_key: str | None = None, queued_by=None) -> OutboundMessage | None:
    """Queue one message. With a dedupe key the same message is never queued twice (None is returned)."""
    if channel not in CHANNELS:
        raise ValueError(f"Unknown channel {channel}")
    values = dict(id=uuid.uuid4(), channel=channel, purpose=purpose, recipient=recipient[:200], subject=subject,
                  body=body, language=language, branch_id=branch_id, customer_id=customer_id, user_id=user_id,
                  contract_id=contract_id, document_id=document_id, attachment_file_id=attachment_file_id,
                  dedupe_key=dedupe_key, queued_by=queued_by, status="QUEUED", attempts=0)
    stmt = insert(OutboundMessage).values(**values)
    if dedupe_key:
        stmt = stmt.on_conflict_do_nothing(constraint="uq_outbound_dedupe")
    row = db.execute(stmt.returning(OutboundMessage.id)).first()
    return db.get(OutboundMessage, row[0]) if row else None


# ------------------------------------------------------------------------------------------------- delivery


class DeliveryError(RuntimeError):
    pass


def _send_email(m: OutboundMessage, attachment: tuple[str, str, bytes] | None) -> str:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = s.email_from or "psms@localhost"
    msg["To"] = m.recipient
    msg["Subject"] = m.subject or "PSMS"
    msg["Message-ID"] = make_msgid(domain="psms.local")
    msg.set_content(m.body)
    if attachment:
        name, ctype, data = attachment
        maintype, _, subtype = ctype.partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream", filename=name)
    backend = s.email_backend.lower()
    if backend == "file":
        return _to_file(m, msg.as_bytes(), ".eml")
    if backend != "smtp":
        raise DeliveryError("Email is not configured")
    if not s.smtp_host:
        raise DeliveryError("SMTP_HOST is not set")
    ctx = ssl.create_default_context()
    try:
        if s.smtp_security == "ssl":
            server = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds, context=ctx)
        else:
            server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds)
        with server:
            if s.smtp_security == "starttls":
                server.starttls(context=ctx)
            if s.smtp_username:
                server.login(s.smtp_username, s.smtp_password)
            server.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        raise DeliveryError(f"SMTP: {exc}") from exc
    return msg["Message-ID"]


def _send_sms(m: OutboundMessage) -> str:
    s = get_settings()
    backend = s.sms_backend.lower()
    if backend == "file":
        return _to_file(m, json.dumps({"to": m.recipient, "message": m.body, "sender": s.sms_sender}, ensure_ascii=False).encode(), ".sms.json")
    if backend != "webhook":
        raise DeliveryError("SMS is not configured")
    from urllib.parse import urlparse
    url = urlparse(s.sms_webhook_url)
    if not (url.scheme == "https" or (url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost"))) or not url.hostname:
        raise DeliveryError("SMS_WEBHOOK_URL must use https")
    req = urllib.request.Request(s.sms_webhook_url, method="POST",
                                 data=json.dumps({"to": m.recipient, "message": m.body, "sender": s.sms_sender,
                                                  "reference": str(m.id)}).encode(),
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {s.sms_webhook_token}"} if s.sms_webhook_token else {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:  # nosec B310 - scheme checked above (https only)
            raw = resp.read(4096).decode(errors="replace")
            if resp.status >= 300:
                raise DeliveryError(f"SMS gateway answered {resp.status}")
    except OSError as exc:
        raise DeliveryError(f"SMS gateway: {exc}") from exc
    try:
        return str(json.loads(raw).get("id") or "")[:200] or "accepted"
    except ValueError:
        return "accepted"


def _to_file(m: OutboundMessage, data: bytes, ext: str) -> str:
    d = Path(get_settings().message_file_dir)
    d.mkdir(parents=True, exist_ok=True)
    name = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{m.channel.lower()}-{m.id}{ext}"
    (d / name).write_bytes(data)
    return f"file:{name}"


def _attachment(db: Session, m: OutboundMessage):
    if not m.attachment_file_id:
        return None
    from app.models.customers import StoredFile
    from app.services import files as files_svc
    f = db.get(StoredFile, m.attachment_file_id)
    return f.original_name, f.content_type, files_svc.read(f)


def deliver(db: Session, m: OutboundMessage) -> bool:
    """Send one queued message; on failure retry with back-off, then mark FAILED and tell the staff."""
    m.attempts += 1
    try:
        ref = _send_email(m, _attachment(db, m)) if m.channel == "EMAIL" else _send_sms(m)
    except DeliveryError as exc:
        m.last_error = str(exc)[:1000]
        if m.attempts >= get_settings().message_max_attempts:
            m.status = "FAILED"
            _scrub(m)
            if m.branch_id:
                from app.services import notifications
                notifications.notify_permission(db, m.branch_id, "message.view", "SYSTEM",
                                                f"{m.channel} to {m.recipient} could not be sent", m.last_error[:300],
                                                link="/messages", severity="WARNING", dedupe_key=f"msgfail:{m.id}")
        else:
            m.run_after = datetime.now(timezone.utc) + timedelta(minutes=2 ** m.attempts)
        log.warning("message not sent", extra={"channel": m.channel, "purpose": m.purpose, "error": m.last_error})
        return False
    m.status, m.sent_at, m.provider_reference, m.last_error = "SENT", datetime.now(timezone.utc), ref, None
    _scrub(m)
    return True


SECRET_PURPOSES = ("PASSWORD_RESET",)
SCRUBBED = "[Contains a one-time sign-in link; not kept after sending]"


def _scrub(m: OutboundMessage) -> None:
    """A password-reset link is a credential: once the message has left (or finally failed) it is not kept."""
    if m.purpose in SECRET_PURPOSES and m.status in ("SENT", "FAILED"):
        m.body = SCRUBBED


def deliver_pending(db: Session, limit: int = 20) -> int:
    rows = db.execute(select(OutboundMessage).where(OutboundMessage.status == "QUEUED",
                                                    OutboundMessage.run_after <= datetime.now(timezone.utc))
                      .order_by(OutboundMessage.created_at).limit(limit).with_for_update(skip_locked=True)).scalars().all()
    sent = 0
    for m in rows:
        sent += deliver(db, m)
    return sent


def row(m: OutboundMessage) -> dict:
    return {"id": str(m.id), "created_at": m.created_at.isoformat() if m.created_at else None, "channel": m.channel,
            "purpose": m.purpose, "recipient": m.recipient, "subject": m.subject, "body": SCRUBBED if m.purpose in SECRET_PURPOSES else m.body, "language": m.language,
            "status": m.status, "attempts": m.attempts, "last_error": m.last_error,
            "sent_at": m.sent_at.isoformat() if m.sent_at else None,
            "customer_id": str(m.customer_id) if m.customer_id else None,
            "contract_id": str(m.contract_id) if m.contract_id else None,
            "document_id": str(m.document_id) if m.document_id else None,
            "has_attachment": m.attachment_file_id is not None}
