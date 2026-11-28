"""Customer management (FR-CUS-001…012, BR-CUS-001…004)."""
import re
import uuid
import unicodedata
from datetime import date, datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import audit, snapshot
from app.core.context import Actor
from app.core.errors import ApiError, not_found, rule
from app.core.numbering import next_number
from app.core.security import decrypt, encrypt, keyed_hash, mask
from app.models.contracts import PawnContract
from app.models.customers import Customer, CustomerContact, CustomerDocument, CustomerIdentification
from app.services import settings as settings_svc

EDITABLE = ["full_name_en", "full_name_km", "date_of_birth", "gender", "nationality", "address", "occupation", "notes",
            "preferred_language"]


def nfc(v: str | None) -> str | None:
    return unicodedata.normalize("NFC", v.strip()) if isinstance(v, str) and v.strip() else None


def normalise_phone(v: str) -> str:
    digits = re.sub(r"[^\d+]", "", v or "")
    plain = digits.lstrip("+")
    if not plain.isdigit() or not 6 <= len(plain) <= 20:
        raise ApiError(422, "VALIDATION_ERROR", "Phone number must contain 6–20 digits",
                       errors=[{"field": "contacts", "message": f"Invalid phone number: {v}"}])
    return plain


def get(db: Session, actor: Actor, customer_id: uuid.UUID, lock: bool = False) -> Customer:
    q = select(Customer).where(Customer.id == customer_id)
    if lock:
        q = q.with_for_update()
    c = db.execute(q).scalar_one_or_none()
    if c is None or c.branch_id not in actor.branch_ids:
        raise not_found("Customer")
    return c


def _check_required(db: Session, data: dict, identifications: list[dict]) -> None:
    required = settings_svc.get(db, "customer.required_fields") or []
    missing = [f for f in required if f != "identification" and not data.get(f)]
    if "identification" in required and not identifications:
        missing.append("identification")
    if missing:
        raise rule("BR-CUS-001", f"Required customer fields missing: {', '.join(missing)}",
                   errors=[{"field": f, "message": "Required by configuration"} for f in missing])


def _validate_contacts(contacts: list[dict]) -> list[dict]:
    out = []
    for c in contacts:
        t = c.get("type", "MOBILE")
        if t not in ("MOBILE", "PHONE", "EMAIL", "OTHER"):
            raise ApiError(422, "VALIDATION_ERROR", f"Unknown contact type {t}")
        value = (c.get("value") or "").strip()
        if t in ("MOBILE", "PHONE"):
            norm = normalise_phone(value)
        elif t == "EMAIL":
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value):
                raise ApiError(422, "VALIDATION_ERROR", f"Invalid email {value}")
            norm = value.lower()
        else:
            norm = value.lower()
        out.append({"type": t, "value": value, "value_normalised": norm, "is_primary": bool(c.get("is_primary")),
                    "consent_sms": bool(c.get("consent_sms")), "consent_email": bool(c.get("consent_email"))})
    primaries = [c for c in out if c["is_primary"] and c["type"] in ("MOBILE", "PHONE")]
    if len(primaries) != 1:
        raise rule("FR-CUS-003", "Exactly one primary phone number is required",
                   errors=[{"field": "contacts", "message": "Mark exactly one phone as primary"}])
    for c in out:
        if c["is_primary"] and c["type"] not in ("MOBILE", "PHONE"):
            c["is_primary"] = False
    return out


def _validate_identification(db: Session, ident: dict) -> dict:
    accepted = settings_svc.require(db, "customer.accepted_id_types")
    t = (ident.get("id_type") or "").strip().upper()
    if t not in accepted:
        raise rule("BR-CUS-001", f"ID type {t or '(blank)'} is not an accepted identification type",
                   errors=[{"field": "id_type", "message": f"Accepted: {', '.join(accepted)}"}])
    number = re.sub(r"\s+", "", ident.get("id_number") or "")
    if not 3 <= len(number) <= 40:
        raise ApiError(422, "VALIDATION_ERROR", "ID number must be 3–40 characters",
                       errors=[{"field": "id_number", "message": "Invalid length"}])
    issue, expiry = ident.get("issue_date"), ident.get("expiry_date")
    if issue and expiry and expiry < issue:
        raise ApiError(422, "VALIDATION_ERROR", "Expiry date is before issue date")
    return {"id_type": t, "id_number": number, "issuer": ident.get("issuer"), "issue_date": issue,
            "expiry_date": expiry, "verification_method": ident.get("verification_method"),
            "verified": bool(ident.get("verified")), "is_primary": bool(ident.get("is_primary"))}


def find_duplicates(db: Session, actor: Actor, name: str, dob: date | None, phones: list[str],
                    id_hashes: list[tuple[str, str]], exclude: uuid.UUID | None = None) -> dict:
    """FR-CUS-005: name + DOB, phone and ID number checks."""
    out = {"id": [], "name_dob": [], "phone": []}
    for t, h in id_hashes:
        q = select(CustomerIdentification.customer_id).where(CustomerIdentification.id_type == t,
                                                             CustomerIdentification.id_number_hash == h)
        out["id"] += [str(x) for x in db.execute(q).scalars() if x != exclude]
    if dob:
        q = select(Customer.id).where(func.lower(Customer.full_name_en) == name.lower(), Customer.date_of_birth == dob)
        out["name_dob"] = [str(x) for x in db.execute(q).scalars() if x != exclude]
    if phones:
        q = select(CustomerContact.customer_id).where(CustomerContact.value_normalised.in_(phones),
                                                      CustomerContact.valid_to.is_(None))
        out["phone"] = sorted({str(x) for x in db.execute(q).scalars() if x != exclude})
    return out


def _dup_summary(db: Session, ids: set[str]) -> list[dict]:
    if not ids:
        return []
    rows = db.execute(select(Customer).where(Customer.id.in_([uuid.UUID(i) for i in ids]))).scalars()
    return [{"id": str(c.id), "customer_number": c.customer_number, "full_name_en": c.full_name_en,
             "status": c.status} for c in rows]


def register(db: Session, actor: Actor, data: dict, contacts: list[dict], identifications: list[dict],
             duplicate_override_reason: str | None = None, confirm_possible_duplicate_reason: str | None = None) -> Customer:
    data = {k: (nfc(v) if isinstance(v, str) else v) for k, v in data.items()}
    if not data.get("full_name_en"):
        raise ApiError(422, "VALIDATION_ERROR", "Full name is required", errors=[{"field": "full_name_en", "message": "Required"}])
    _check_required(db, data, identifications)
    contacts = _validate_contacts(contacts)
    idents = [_validate_identification(db, i) for i in identifications]
    hashes = [(i["id_type"], keyed_hash(i["id_number"])) for i in idents]
    phones = [c["value_normalised"] for c in contacts if c["type"] in ("MOBILE", "PHONE")]
    dups = find_duplicates(db, actor, data["full_name_en"], data.get("date_of_birth"), phones, hashes)
    if dups["id"]:
        # BR-CUS-004: exact ID match blocks creation unless overridden by MANAGER (customer.override.approve) with reason
        if not (duplicate_override_reason and actor.can("customer.override.approve")):
            raise ApiError(409, "POSSIBLE_DUPLICATE", "A customer with the same identification already exists",
                           rule_id="BR-CUS-004", extra={"duplicates": _dup_summary(db, set(dups["id"])),
                                                        "match": "id", "override_requires": "customer.override.approve"})
    soft = set(dups["name_dob"]) | set(dups["phone"])
    if soft and not confirm_possible_duplicate_reason and not duplicate_override_reason:
        raise ApiError(409, "POSSIBLE_DUPLICATE", "Possible duplicate customer (same name and date of birth, or phone)",
                       rule_id="FR-CUS-005", extra={"duplicates": _dup_summary(db, soft), "match": "soft"})
    c = Customer(branch_id=actor.branch_id, customer_number=next_number(db, actor.branch_id, "customer", actor.business_date),
                 created_by=actor.user_id, status="ACTIVE", **{k: data.get(k) for k in EDITABLE if k in data})
    c.preferred_language = data.get("preferred_language") or "en"
    db.add(c)
    db.flush()
    for ct in contacts:
        db.add(CustomerContact(customer_id=c.id, **ct))
    for i in idents:
        _add_ident(db, actor, c, i, duplicate_override_reason if dups["id"] else None)
    audit(db, actor, "customer.create", entity_type="customer", entity_id=c.id,
          after={**snapshot(c, ["customer_number", "full_name_en", "status"]), "contacts": len(contacts),
                 "identifications": len(idents)},
          reason=duplicate_override_reason or confirm_possible_duplicate_reason)
    if dups["id"]:
        audit(db, actor, "customer.duplicate_override", entity_type="customer", entity_id=c.id,
              after={"duplicates": dups["id"]}, reason=duplicate_override_reason)
    return c


def _add_ident(db, actor, c, i, override_reason=None) -> CustomerIdentification:
    now = datetime.now(timezone.utc)
    rec = CustomerIdentification(customer_id=c.id, id_type=i["id_type"], id_number_enc=encrypt(i["id_number"]),
                                 id_number_hash=keyed_hash(i["id_number"]), id_last4=i["id_number"][-4:],
                                 issuer=i.get("issuer"), issue_date=i.get("issue_date"), expiry_date=i.get("expiry_date"),
                                 verification_method=i.get("verification_method"), is_primary=i.get("is_primary", False),
                                 verified_by=actor.user_id if i.get("verified") else None,
                                 verified_at=now if i.get("verified") else None,
                                 duplicate_override_reason=override_reason, created_by=actor.user_id)
    db.add(rec)
    db.flush()
    return rec


def add_identification(db: Session, actor: Actor, customer_id: uuid.UUID, ident: dict,
                       duplicate_override_reason: str | None = None) -> CustomerIdentification:
    c = get(db, actor, customer_id, lock=True)
    i = _validate_identification(db, ident)
    h = keyed_hash(i["id_number"])
    others = db.execute(select(CustomerIdentification.customer_id).where(
        CustomerIdentification.id_type == i["id_type"], CustomerIdentification.id_number_hash == h)).scalars().all()
    if c.id in others:
        raise ApiError(409, "CONFLICT", "This identification is already recorded for the customer")
    if others and not (duplicate_override_reason and actor.can("customer.override.approve")):
        raise ApiError(409, "POSSIBLE_DUPLICATE", "Identification already recorded for another customer",
                       rule_id="BR-CUS-004", extra={"duplicates": _dup_summary(db, {str(x) for x in others})})
    rec = _add_ident(db, actor, c, i, duplicate_override_reason if others else None)
    audit(db, actor, "customer.identification.add", entity_type="customer", entity_id=c.id,
          after={"id_type": rec.id_type, "id_last4": rec.id_last4, "verified": bool(rec.verified_at)},
          reason=duplicate_override_reason)
    return rec


def verify_identification(db: Session, actor: Actor, customer_id: uuid.UUID, ident_id: uuid.UUID, method: str):
    c = get(db, actor, customer_id)
    rec = db.get(CustomerIdentification, ident_id)
    if rec is None or rec.customer_id != c.id:
        raise not_found("Identification")
    rec.verified_by, rec.verified_at, rec.verification_method = actor.user_id, datetime.now(timezone.utc), method
    audit(db, actor, "customer.identification.verify", entity_type="customer", entity_id=c.id,
          after={"identification_id": str(rec.id), "method": method})
    return rec


def reveal_identification(db: Session, actor: Actor, customer_id: uuid.UUID, ident_id: uuid.UUID, reason: str) -> str:
    c = get(db, actor, customer_id)
    rec = db.get(CustomerIdentification, ident_id)
    if rec is None or rec.customer_id != c.id:
        raise not_found("Identification")
    audit(db, actor, "customer.identification.reveal", entity_type="customer", entity_id=c.id,
          after={"identification_id": str(rec.id), "id_type": rec.id_type}, reason=reason)
    return decrypt(rec.id_number_enc)


def update(db: Session, actor: Actor, customer_id: uuid.UUID, changes: dict, row_version: int,
           contacts: list[dict] | None = None) -> Customer:
    c = get(db, actor, customer_id, lock=True)
    if c.row_version != row_version:
        raise ApiError(409, "STALE_VERSION", "The customer was changed by another user. Reload to continue.")
    before = snapshot(c, EDITABLE)
    for k, v in changes.items():
        if k in EDITABLE:
            setattr(c, k, nfc(v) if isinstance(v, str) else v)
    if not c.full_name_en:
        raise ApiError(422, "VALIDATION_ERROR", "Full name is required")
    _check_required(db, {k: getattr(c, k) for k in EDITABLE}, [1] if db.execute(select(CustomerIdentification.id).where(
        CustomerIdentification.customer_id == c.id)).first() else [])
    contact_change = None
    if contacts is not None:
        new = _validate_contacts(contacts)
        now = datetime.now(timezone.utc)
        old = db.execute(select(CustomerContact).where(CustomerContact.customer_id == c.id,
                                                       CustomerContact.valid_to.is_(None))).scalars().all()
        for o in old:
            o.valid_to = now
        db.flush()
        for ct in new:
            db.add(CustomerContact(customer_id=c.id, **ct))
        contact_change = {"before": [o.value for o in old], "after": [n["value"] for n in new]}
    c.row_version += 1
    c.updated_at, c.updated_by = datetime.now(timezone.utc), actor.user_id
    audit(db, actor, "customer.update", entity_type="customer", entity_id=c.id, before=before,
          after={**snapshot(c, EDITABLE), "contacts": contact_change})
    return c


def set_status(db: Session, actor: Actor, customer_id: uuid.UUID, status: str, reason: str) -> Customer:
    from app.models.customers import CUSTOMER_STATUSES
    if status not in CUSTOMER_STATUSES:
        raise ApiError(422, "VALIDATION_ERROR", f"Status must be one of {', '.join(CUSTOMER_STATUSES)}")
    c = get(db, actor, customer_id, lock=True)
    before = c.status
    c.status, c.status_reason = status, reason
    c.row_version += 1
    audit(db, actor, "customer.status", entity_type="customer", entity_id=c.id, before={"status": before},
          after={"status": status}, reason=reason)
    return c


def search(db: Session, actor: Actor, q: str | None, status: str | None, id_number: str | None = None):
    stmt = select(Customer).where(Customer.branch_id.in_(actor.branch_ids))
    if status:
        stmt = stmt.where(Customer.status == status)
    if id_number:
        if not actor.can("customer.id.view"):
            raise ApiError(403, "PERMISSION_DENIED", "Searching by ID number requires customer.id.view")
        h = keyed_hash(id_number)
        stmt = stmt.where(Customer.id.in_(select(CustomerIdentification.customer_id)
                                          .where(CustomerIdentification.id_number_hash == h)))
        audit(db, actor, "customer.search.id_number", entity_type="customer")
    if q:
        q = q.strip()
        if len(q) < 2:
            raise ApiError(422, "VALIDATION_ERROR", "Search text must be at least 2 characters")
        digits = re.sub(r"\D", "", q)
        conds = [Customer.customer_number.ilike(f"%{q}%"), Customer.full_name_en.ilike(f"%{q}%"),
                 Customer.full_name_km.ilike(f"%{q}%"),
                 Customer.id.in_(select(PawnContract.customer_id).where(or_(
                     PawnContract.contract_number.ilike(f"%{q}%"), PawnContract.ticket_number.ilike(f"%{q}%"))))]
        if len(digits) >= 3:
            conds.append(Customer.id.in_(select(CustomerContact.customer_id).where(
                CustomerContact.value_normalised.like(f"%{digits}%"))))
        stmt = stmt.where(or_(*conds))
    return stmt


def primary_phone(db: Session, customer_id: uuid.UUID) -> str | None:
    return db.execute(select(CustomerContact.value).where(CustomerContact.customer_id == customer_id,
                                                          CustomerContact.is_primary.is_(True),
                                                          CustomerContact.valid_to.is_(None))).scalar_one_or_none()


def serialize(db: Session, actor: Actor, c: Customer, detail: bool = False) -> dict:
    sensitive_ok = actor.can("customer.id.view") or actor.can("customer.edit")
    idents = db.execute(select(CustomerIdentification).where(CustomerIdentification.customer_id == c.id)
                        .order_by(CustomerIdentification.created_at)).scalars().all()
    out = {
        "id": str(c.id), "customer_number": c.customer_number, "full_name_en": c.full_name_en,
        "full_name_km": c.full_name_km, "status": c.status, "status_reason": c.status_reason,
        "primary_phone": primary_phone(db, c.id), "preferred_language": c.preferred_language,
        "created_at": c.created_at.isoformat() if c.created_at else None, "row_version": c.row_version,
        "masked_id": mask(idents[0].id_last4) if idents else None,
        "date_of_birth": c.date_of_birth.isoformat() if (c.date_of_birth and sensitive_ok) else ("••••" if c.date_of_birth else None),
        "address": c.address if sensitive_ok else ("••••" if c.address else None),
    }
    if detail:
        today = actor.business_date or date.today()
        out.update({
            "gender": c.gender, "nationality": c.nationality, "occupation": c.occupation, "notes": c.notes,
            "sensitive_visible": sensitive_ok,
            "contacts": [{"id": str(x.id), "type": x.type, "value": x.value, "is_primary": x.is_primary,
                          "consent_sms": x.consent_sms, "consent_email": x.consent_email}
                         for x in db.execute(select(CustomerContact).where(CustomerContact.customer_id == c.id,
                                                                           CustomerContact.valid_to.is_(None))).scalars()],
            "identifications": [{"id": str(i.id), "id_type": i.id_type, "masked_number": mask(i.id_last4),
                                 "issuer": i.issuer, "issue_date": i.issue_date.isoformat() if i.issue_date else None,
                                 "expiry_date": i.expiry_date.isoformat() if i.expiry_date else None,
                                 "expired": bool(i.expiry_date and i.expiry_date < today),
                                 "verified": i.verified_at is not None, "verification_method": i.verification_method,
                                 "verified_at": i.verified_at.isoformat() if i.verified_at else None,
                                 "is_primary": i.is_primary, "duplicate_override": i.duplicate_override_reason is not None}
                                for i in idents],
            "documents": [{"id": str(d.id), "file_id": str(d.file_id), "doc_type": d.doc_type,
                           "is_sensitive": d.is_sensitive, "created_at": d.created_at.isoformat()}
                          for d in db.execute(select(CustomerDocument).where(CustomerDocument.customer_id == c.id)
                                              .order_by(CustomerDocument.created_at.desc())).scalars()
                          if sensitive_ok or not d.is_sensitive],
        })
    return out


def has_valid_identification(db: Session, customer_id: uuid.UUID, on: date) -> bool:
    """BR-CUS-002: at least one verified identification unexpired on the given date."""
    return db.execute(select(CustomerIdentification.id).where(
        CustomerIdentification.customer_id == customer_id, CustomerIdentification.verified_at.is_not(None),
        or_(CustomerIdentification.expiry_date.is_(None), CustomerIdentification.expiry_date >= on))).first() is not None
