"""Data retention and anonymisation (NFR-PRIV-004).

Retention periods are a business policy (`privacy.retention`, owner-approved, OQ-18); while it is unconfigured nothing
is anonymised. A manager previews the run, then requests it; it executes only when the business owner approves the
DATA_RETENTION request, and every anonymised customer is audited (without personal data).

What is anonymised: the customer's names, birth date, address and other profile fields, contact values and consent,
identification numbers (the encrypted value, hash and last digits), photographs and uploaded customer documents
(files deleted from storage), and the text of outgoing messages. What is kept: contracts, ledger entries, payments,
custody and cash records, issued documents and the audit trail — financial, custody and audit records are legal
records and are never deleted (CN-04). Only customers with every contract closed, no customer credit and no activity
within the retention period are eligible.
"""
import secrets
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError
from app.core.security import encrypt
from app.models.contracts import PawnContract, Payment
from app.models.customers import ContactLog, Customer, CustomerContact, CustomerDocument, CustomerIdentification, StoredFile
from app.models.system import OutboundMessage
from app.services import approvals, ledger
from app.services import settings as settings_svc

CLOSED = ("REDEEMED", "FORFEITED", "CANCELLED")
REMOVED = "[removed under retention policy]"
SAMPLE = 50


def policy(db: Session) -> dict:
    p = settings_svc.get(db, "privacy.retention")
    if not p:
        raise ApiError(422, "POLICY_NOT_CONFIGURED", "The retention policy (privacy.retention) has not been configured and "
                       "approved; nothing can be anonymised", rule_id="NFR-PRIV-004")
    return p


def _cutoffs(p: dict, today: date) -> tuple[datetime, datetime]:
    years = p["customer_years_after_last_activity"]
    try:
        customer_cut = today.replace(year=today.year - years)
    except ValueError:                                   # 29 February
        customer_cut = today.replace(year=today.year - years, day=28)
    to_ts = lambda d: datetime.combine(d, time.min, timezone.utc)  # noqa: E731
    return to_ts(customer_cut), to_ts(today - timedelta(days=p["message_days"]))


def _last_activity(db: Session, c: Customer) -> datetime:
    contracts = select(PawnContract.id).where(PawnContract.customer_id == c.id)
    stamps = [c.created_at, c.updated_at,
              db.execute(select(func.max(PawnContract.created_at)).where(PawnContract.customer_id == c.id)).scalar(),
              db.execute(select(func.max(Payment.created_at)).where(Payment.contract_id.in_(contracts))).scalar(),
              db.execute(select(func.max(ContactLog.contacted_at)).where(ContactLog.customer_id == c.id)).scalar()]
    return max(s for s in stamps if s is not None)


def _eligible(db: Session, c: Customer, cut: datetime) -> bool:
    if c.anonymised_at is not None:
        return False
    contracts = db.execute(select(PawnContract).where(PawnContract.customer_id == c.id)).scalars().all()
    if any(k.status not in CLOSED for k in contracts):
        return False
    if any(ledger.credit_available(db, k.id) > Decimal("0") for k in contracts):
        return False
    return _last_activity(db, c) < cut


def candidates(db: Session, branch_id: uuid.UUID, today: date, p: dict) -> list[Customer]:
    cut, _ = _cutoffs(p, today)
    rows = db.execute(select(Customer).where(Customer.branch_id == branch_id, Customer.anonymised_at.is_(None),
                                             Customer.created_at < cut).order_by(Customer.customer_number)).scalars().all()
    return [c for c in rows if _eligible(db, c, cut)]


def _old_messages(db: Session, branch_id: uuid.UUID, before: datetime):
    return select(OutboundMessage).where(OutboundMessage.branch_id == branch_id, OutboundMessage.created_at < before,
                                         OutboundMessage.status != "QUEUED", OutboundMessage.body != REMOVED)


def preview(db: Session, actor: Actor) -> dict:
    p = policy(db)
    cust = candidates(db, actor.branch_id, actor.business_date, p)
    cut, msg_cut = _cutoffs(p, actor.business_date)
    n_msg = db.execute(select(func.count()).select_from(_old_messages(db, actor.branch_id, msg_cut).subquery())).scalar()
    return {"policy": p, "customer_cutoff": cut.date().isoformat(), "message_cutoff": msg_cut.date().isoformat(),
            "customers": len(cust), "messages": n_msg,
            "sample": [{"id": str(c.id), "customer_number": c.customer_number,
                        "last_activity": _last_activity(db, c).date().isoformat()} for c in cust[:SAMPLE]]}


def request_run(db: Session, actor: Actor, reason: str) -> dict:
    pv = preview(db, actor)
    if not pv["customers"] and not pv["messages"]:
        raise ApiError(422, "BUSINESS_RULE_VIOLATION", "Nothing is due for anonymisation under the retention policy",
                       rule_id="NFR-PRIV-004")
    req = approvals.create(db, actor, "DATA_RETENTION", "branch", actor.branch_id,
                           f"Anonymise {pv['customers']} customer record(s) and {pv['messages']} message(s) under the "
                           f"retention policy", reason,
                           payload={"customer_cutoff": pv["customer_cutoff"], "message_cutoff": pv["message_cutoff"],
                                    "policy": pv["policy"]})
    return {**pv, "approval_request_id": str(req.id), "request_number": req.request_number}


def anonymise(db: Session, actor: Actor, c: Customer) -> None:
    from app.core.storage import storage
    now = datetime.now(timezone.utc)
    files = [d.file_id for d in db.execute(select(CustomerDocument).where(CustomerDocument.customer_id == c.id)).scalars()]
    if c.photo_file_id:
        files.append(c.photo_file_id)
    for fid in dict.fromkeys(files):
        f = db.get(StoredFile, fid)
        if f is not None and f.deleted_at is None:
            storage().delete(f.storage_key)
            f.deleted_at, f.original_name = now, "removed"
    for ct in db.execute(select(CustomerContact).where(CustomerContact.customer_id == c.id)).scalars():
        ct.value = ct.value_normalised = f"removed-{ct.id.hex[:12]}"
        ct.consent_sms = ct.consent_email = False
        ct.valid_to = ct.valid_to or now
    for i in db.execute(select(CustomerIdentification).where(CustomerIdentification.customer_id == c.id)).scalars():
        i.id_number_enc, i.id_number_hash, i.id_last4 = encrypt(REMOVED), secrets.token_hex(32), "----"
        i.issuer = None
    c.full_name_en, c.full_name_km = f"Anonymised customer {c.customer_number}", None
    c.date_of_birth = c.gender = c.nationality = c.address = c.occupation = c.notes = c.photo_file_id = None
    c.status_reason = None
    c.anonymised_at, c.updated_at, c.updated_by = now, now, actor.user_id
    c.row_version += 1
    audit(db, actor, "privacy.anonymise", entity_type="customer", entity_id=c.id,
          after={"customer_number": c.customer_number, "files_deleted": len(files)})


def _exec(db: Session, actor: Actor, req) -> dict:
    p = policy(db)                                                   # the policy may have been withdrawn meanwhile
    cust = candidates(db, req.branch_id, actor.business_date, p)     # eligibility re-checked at execution
    for c in cust:
        anonymise(db, actor, c)
    _, msg_cut = _cutoffs(p, actor.business_date)
    n_msg = 0
    for m in db.execute(_old_messages(db, req.branch_id, msg_cut)).scalars():
        m.body, m.recipient, m.subject = REMOVED, "removed", None
        n_msg += 1
    out = {"customers_anonymised": len(cust), "messages_cleared": n_msg}
    audit(db, actor, "privacy.retention.run", entity_type="branch", entity_id=req.branch_id, after=out)
    return out


approvals.register("DATA_RETENTION", _exec, None, link=lambda r: "/settings/retention")
