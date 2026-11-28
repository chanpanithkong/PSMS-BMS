"""Pawn items, categories, appraisal, photos, custody, incidents, stock counts (FR-ITM-*, FR-INV-001…005)."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import audit, snapshot
from app.core.context import Actor
from app.core.errors import ApiError, invalid_state, not_found, rule
from app.core.money import ISO_MINOR_UNITS, round_money
from app.core.numbering import next_number
from app.models.config import ItemCategory, StorageLocation
from app.models.contracts import ContractItem, PawnContract
from app.models.items import (ItemAppraisal, ItemIncident, ItemMovement, ItemPhoto, PawnItem, StockCount,
                              StockCountLine)
from app.services import approvals, notifications

# Item status model (FR-ITM-010). Key: current status → allowed next statuses.
TRANSITIONS = {
    "DRAFT": {"IN_CUSTODY", "RETURNED"},
    "IN_CUSTODY": {"RELEASE_PENDING", "RELEASED", "FORFEITED", "MISSING", "DAMAGED", "RETURNED"},
    "RELEASE_PENDING": {"RELEASED", "IN_CUSTODY", "MISSING", "DAMAGED"},
    "RELEASED": {"IN_CUSTODY", "RELEASE_PENDING"},    # only via same-day release reversal (FR-RED-009)
    "FORFEITED": {"DISPOSAL_APPROVED", "MISSING", "DAMAGED"},
    "DISPOSAL_APPROVED": {"DISPOSED", "FORFEITED", "MISSING", "DAMAGED"},
    "DISPOSED": set(),
    "MISSING": {"IN_CUSTODY", "RELEASE_PENDING", "FORFEITED", "DISPOSAL_APPROVED", "DAMAGED"},
    "DAMAGED": {"IN_CUSTODY", "RELEASE_PENDING", "FORFEITED", "DISPOSAL_APPROVED", "MISSING"},
    "RETURNED": set(),
}
CONDITION_GRADES = ("NEW", "EXCELLENT", "GOOD", "FAIR", "POOR", "DAMAGED")


def transition(item: PawnItem, new: str, *, via_reversal: bool = False) -> str:
    if new not in TRANSITIONS.get(item.status, set()) or (item.status == "RELEASED" and not via_reversal):
        raise invalid_state(f"Item {item.item_number} cannot move from {item.status} to {new}")
    old, item.status = item.status, new
    item.row_version += 1
    return old


def get(db: Session, actor: Actor, item_id: uuid.UUID, lock: bool = False) -> PawnItem:
    q = select(PawnItem).where(PawnItem.id == item_id)
    if lock:
        q = q.with_for_update()
    it = db.execute(q).scalar_one_or_none()
    if it is None or it.branch_id not in actor.branch_ids:
        raise not_found("Item")
    return it


def by_number(db: Session, actor: Actor, item_number: str) -> PawnItem | None:
    return db.execute(select(PawnItem).where(PawnItem.item_number == item_number.strip(),
                                             PawnItem.branch_id.in_(actor.branch_ids))).scalar_one_or_none()


# ------------------------------------------------------------------------------------------------ categories


ATTR_TYPES = ("number", "text", "select", "boolean")


def validate_schema(schema: list[dict]) -> list[dict]:
    keys = set()
    out = []
    for a in schema:
        k = (a.get("key") or "").strip()
        if not k or not k.replace("_", "").isalnum() or k in keys:
            raise ApiError(422, "VALIDATION_ERROR", f"Invalid or duplicate attribute key: {k!r}")
        keys.add(k)
        t = a.get("type", "text")
        if t not in ATTR_TYPES:
            raise ApiError(422, "VALIDATION_ERROR", f"Attribute {k}: type must be one of {', '.join(ATTR_TYPES)}")
        if t == "select" and not a.get("options"):
            raise ApiError(422, "VALIDATION_ERROR", f"Attribute {k}: options required for select")
        out.append({"key": k, "label": a.get("label") or k, "type": t, "required": bool(a.get("required")),
                    "options": a.get("options") or [], "unit": a.get("unit")})
    return out


def save_category(db: Session, actor: Actor, data: dict, category_id: uuid.UUID | None = None) -> ItemCategory:
    schema = validate_schema(data.get("attribute_schema") or [])
    if category_id:
        cat = db.get(ItemCategory, category_id)
        if cat is None:
            raise not_found("Category")
        before = snapshot(cat)
    else:
        if db.execute(select(ItemCategory.id).where(ItemCategory.code == data["code"].upper())).first():
            raise ApiError(409, "CONFLICT", "Category code already exists")
        cat = ItemCategory(code=data["code"].upper())
        db.add(cat)
        before = None
    cat.name_en, cat.name_km = data["name_en"], data.get("name_km")
    cat.parent_id = data.get("parent_id")
    cat.attribute_schema, cat.condition_checklist = schema, data.get("condition_checklist") or []
    cat.max_ltv = data.get("max_ltv")
    cat.min_photos = data.get("min_photos", 0)
    if "is_active" in data and data["is_active"] is not None:
        cat.is_active = data["is_active"]      # categories in use are deactivated, never deleted (FR-ITM-002)
    db.flush()
    audit(db, actor, "item_category.save", entity_type="item_category", entity_id=cat.id, before=before, after=snapshot(cat))
    return cat


def validate_attributes(cat: ItemCategory, attrs: dict) -> dict:
    out, errors = {}, []
    for a in cat.attribute_schema or []:
        v = attrs.get(a["key"])
        if v in (None, ""):
            if a["required"]:
                errors.append({"field": f"attributes.{a['key']}", "message": f"{a['label']} is required"})
            continue
        if a["type"] == "number":
            try:
                d = Decimal(str(v))
                if d < 0:
                    raise ValueError
                out[a["key"]] = str(d)
            except Exception:
                errors.append({"field": f"attributes.{a['key']}", "message": f"{a['label']} must be a non-negative number"})
        elif a["type"] == "select":
            if v not in a["options"]:
                errors.append({"field": f"attributes.{a['key']}", "message": f"{a['label']}: choose one of {', '.join(a['options'])}"})
            out[a["key"]] = v
        elif a["type"] == "boolean":
            out[a["key"]] = bool(v)
        else:
            out[a["key"]] = str(v)[:500]
    unknown = set(attrs) - {a["key"] for a in cat.attribute_schema or []}
    if unknown:
        errors.append({"field": "attributes", "message": f"Unknown attributes: {', '.join(sorted(unknown))}"})
    if errors:
        raise ApiError(422, "VALIDATION_ERROR", "Item attributes do not match the category definition", errors=errors)
    return out


# ------------------------------------------------------------------------------------------------ items


def register(db: Session, actor: Actor, data: dict) -> PawnItem:
    from app.services import customers as customers_svc
    cust = customers_svc.get(db, actor, data["customer_id"])
    cat = db.get(ItemCategory, data["category_id"])
    if cat is None or not cat.is_active:
        raise ApiError(422, "VALIDATION_ERROR", "Category not found or inactive")
    if data["currency"] not in ISO_MINOR_UNITS:
        raise ApiError(422, "VALIDATION_ERROR", "Unsupported currency")
    if data["condition_grade"] not in CONDITION_GRADES:
        raise ApiError(422, "VALIDATION_ERROR", f"Condition grade must be one of {', '.join(CONDITION_GRADES)}")
    attrs = validate_attributes(cat, data.get("attributes") or {})
    market, assessed = data["market_value"], data["assessed_value"]
    if market < 0 or assessed < 0:
        raise ApiError(422, "VALIDATION_ERROR", "Values must not be negative")
    market, assessed = round_money(market, data["currency"]), round_money(assessed, data["currency"])
    serial = (data.get("serial_number") or "").strip() or None
    if serial:
        dup = db.execute(select(PawnItem.item_number).where(func.upper(PawnItem.serial_number) == serial.upper())).scalars().all()
        if dup and not data.get("serial_duplicate_reason"):
            raise ApiError(409, "POSSIBLE_DUPLICATE", f"Serial number already recorded on item(s) {', '.join(dup)}",
                           rule_id="BR-ITM-002", extra={"duplicates": dup})
    item = PawnItem(branch_id=actor.branch_id, item_number=next_number(db, actor.branch_id, "item", actor.business_date),
                    customer_id=cust.id, category_id=cat.id, description=data["description"], brand=data.get("brand"),
                    model=data.get("model"), serial_number=serial,
                    serial_duplicate_reason=data.get("serial_duplicate_reason") if serial else None,
                    quantity=data.get("quantity") or 1, attributes=attrs, identifying_marks=data.get("identifying_marks"),
                    condition_grade=data["condition_grade"], condition_notes=data.get("condition_notes"),
                    checklist=data.get("checklist") or {}, accessories=data.get("accessories"),
                    currency=data["currency"], market_value=market, assessed_value=assessed,
                    valuation_basis=data["valuation_basis"], valuation_date=data.get("valuation_date") or actor.business_date,
                    appraised_by=actor.user_id, created_by=actor.user_id, status="DRAFT")
    db.add(item)
    db.flush()
    db.add(ItemAppraisal(item_id=item.id, stage="INTAKE", condition_grade=item.condition_grade,
                         condition_notes=item.condition_notes, market_value=market, assessed_value=assessed,
                         valuation_basis=item.valuation_basis, attributes=attrs, appraised_by=actor.user_id))
    audit(db, actor, "item.create", entity_type="item", entity_id=item.id,
          after=snapshot(item, ["item_number", "customer_id", "category_id", "description", "serial_number",
                                "market_value", "assessed_value", "currency", "status"]),
          reason=item.serial_duplicate_reason)
    if assessed > market:
        # FR-ITM-007 AC1: collateral value above market value requires MANAGER approval
        req = approvals.create(db, actor, "VALUATION_EXCEPTION", "item", item.id,
                               f"Collateral value {assessed} above market value {market} for {item.item_number}",
                               data.get("valuation_exception_reason") or "Assessed value exceeds estimated market value",
                               amount=assessed, currency=item.currency, payload={"item_number": item.item_number})
        item.valuation_approval_id = req.id
    return item


def valuation_ok(db: Session, item: PawnItem) -> bool:
    if item.assessed_value <= item.market_value:
        return True
    if item.valuation_approval_id is None:
        return False
    from app.models.auth import ApprovalRequest
    req = db.get(ApprovalRequest, item.valuation_approval_id)
    return req is not None and req.status == "EXECUTED"


def update_draft(db: Session, actor: Actor, item_id: uuid.UUID, changes: dict, row_version: int) -> PawnItem:
    item = get(db, actor, item_id, lock=True)
    if item.status != "DRAFT":
        raise invalid_state("Only draft items can be edited; record later observations as condition notes")
    if db.execute(select(ContractItem).join(PawnContract).where(
            ContractItem.item_id == item.id, ContractItem.active.is_(True),
            PawnContract.status.in_(("PENDING_APPROVAL", "APPROVED")))).first():
        raise invalid_state("Item is on a contract awaiting approval or disbursement")
    if item.row_version != row_version:
        raise ApiError(409, "STALE_VERSION", "Item changed by another user")
    before = snapshot(item)
    cat = db.get(ItemCategory, changes.get("category_id") or item.category_id)
    for k in ("description", "brand", "model", "identifying_marks", "condition_notes", "accessories",
              "valuation_basis", "quantity", "checklist"):
        if k in changes and changes[k] is not None:
            setattr(item, k, changes[k])
    if "condition_grade" in changes and changes["condition_grade"]:
        if changes["condition_grade"] not in CONDITION_GRADES:
            raise ApiError(422, "VALIDATION_ERROR", "Invalid condition grade")
        item.condition_grade = changes["condition_grade"]
    if "attributes" in changes and changes["attributes"] is not None:
        item.attributes = validate_attributes(cat, changes["attributes"])
    for k in ("market_value", "assessed_value"):
        if changes.get(k) is not None:
            setattr(item, k, round_money(changes[k], item.currency))
    if changes.get("valuation_exception_reason") is None and item.assessed_value > item.market_value and not valuation_ok(db, item):
        pending = approvals.pending_for(db, "item", item.id, "VALUATION_EXCEPTION")
        if not pending:
            req = approvals.create(db, actor, "VALUATION_EXCEPTION", "item", item.id,
                                   f"Collateral value {item.assessed_value} above market value {item.market_value}",
                                   "Assessed value exceeds estimated market value", amount=item.assessed_value,
                                   currency=item.currency)
            item.valuation_approval_id = req.id
    item.row_version += 1
    db.add(ItemAppraisal(item_id=item.id, stage="REAPPRAISAL", condition_grade=item.condition_grade,
                         condition_notes=item.condition_notes, market_value=item.market_value,
                         assessed_value=item.assessed_value, valuation_basis=item.valuation_basis,
                         attributes=item.attributes, appraised_by=actor.user_id))
    audit(db, actor, "item.update", entity_type="item", entity_id=item.id, before=before, after=snapshot(item))
    return item


def add_observation(db: Session, actor: Actor, item_id: uuid.UUID, notes: str, grade: str | None) -> ItemAppraisal:
    item = get(db, actor, item_id)
    rec = ItemAppraisal(item_id=item.id, stage="OBSERVATION", condition_grade=grade, condition_notes=notes,
                        appraised_by=actor.user_id)
    db.add(rec)
    audit(db, actor, "item.observation", entity_type="item", entity_id=item.id, after={"notes": notes, "grade": grade})
    return rec


def add_photo(db: Session, actor: Actor, item_id: uuid.UUID, file_id: uuid.UUID, stage: str) -> ItemPhoto:
    item = get(db, actor, item_id)
    if stage == "INTAKE" and not actor.can("item.edit"):
        raise ApiError(403, "PERMISSION_DENIED", "Intake photos require item.edit")
    if stage != "INTAKE" and not (actor.can("custody.manage") or actor.can("item.edit")):
        raise ApiError(403, "PERMISSION_DENIED", "Requires custody.manage")
    p = ItemPhoto(item_id=item.id, file_id=file_id, stage=stage, taken_by=actor.user_id)
    db.add(p)
    db.flush()
    audit(db, actor, "item.photo.add", entity_type="item", entity_id=item.id, after={"stage": stage, "file_id": str(file_id)})
    return p


def photo_count(db: Session, item_id: uuid.UUID, stage: str = "INTAKE") -> int:
    return db.execute(select(func.count()).where(ItemPhoto.item_id == item_id, ItemPhoto.stage == stage)).scalar()


def open_incident(db: Session, item_id: uuid.UUID) -> ItemIncident | None:
    return db.execute(select(ItemIncident).where(ItemIncident.item_id == item_id, ItemIncident.status == "OPEN")).scalars().first()


# ------------------------------------------------------------------------------------------------ custody


def record_movement(db: Session, actor: Actor, item: PawnItem, movement_type: str, to_location: uuid.UUID | None,
                    reason: str | None, ref_type: str | None = None, ref_id: uuid.UUID | None = None,
                    status_before: str | None = None, confirmed_by: uuid.UUID | None = None) -> ItemMovement:
    m = ItemMovement(item_id=item.id, movement_type=movement_type, from_location_id=item.current_location_id,
                     to_location_id=to_location, status_before=status_before or item.status, status_after=item.status,
                     reason=reason, reference_type=ref_type, reference_id=ref_id, performed_by=actor.user_id,
                     confirmed_by=confirmed_by)
    item.current_location_id = to_location
    db.add(m)
    db.flush()
    return m


def _location(db: Session, actor: Actor, location_id: uuid.UUID) -> StorageLocation:
    loc = db.get(StorageLocation, location_id)
    if loc is None or loc.branch_id not in actor.branch_ids or not loc.is_active:
        raise ApiError(422, "VALIDATION_ERROR", "Storage location not found or inactive")
    return loc


def capacity_warning(db: Session, loc: StorageLocation) -> str | None:
    if loc.capacity is None:
        return None
    n = db.execute(select(func.count()).where(PawnItem.current_location_id == loc.id)).scalar()
    return f"Location {loc.code} is at {n}/{loc.capacity} capacity" if n >= loc.capacity else None


def confirm_intake(db: Session, actor: Actor, item_id: uuid.UUID, location_id: uuid.UUID, seal_number: str | None,
                   notes: str | None) -> tuple[PawnItem, str | None]:
    """FR-INV-001: custodian confirms physical receipt after contract activation."""
    item = get(db, actor, item_id, lock=True)
    if item.status != "IN_CUSTODY" or item.intake_confirmed_at is not None:
        raise invalid_state("Item is not awaiting intake confirmation (contract must be Active)")
    loc = _location(db, actor, location_id)
    item.seal_number = seal_number
    item.intake_confirmed_at = datetime.now(timezone.utc)
    record_movement(db, actor, item, "INTAKE", loc.id, notes or "Intake confirmed", "item", item.id)
    audit(db, actor, "custody.intake", entity_type="item", entity_id=item.id,
          after={"location": loc.code, "seal_number": seal_number})
    return item, capacity_warning(db, loc)


def move(db: Session, actor: Actor, item_id: uuid.UUID, movement_type: str, to_location_id: uuid.UUID, reason: str):
    item = get(db, actor, item_id, lock=True)
    if movement_type not in ("TRANSFER", "RETRIEVE", "RETURN_TO_LOCATION"):
        raise ApiError(422, "VALIDATION_ERROR", "Movement type must be TRANSFER, RETRIEVE or RETURN_TO_LOCATION")
    if item.status not in ("IN_CUSTODY", "RELEASE_PENDING", "FORFEITED", "DISPOSAL_APPROVED", "DAMAGED"):
        raise invalid_state(f"Item in status {item.status} cannot be moved")
    if item.current_location_id is None:
        raise invalid_state("Item intake has not been confirmed")
    loc = _location(db, actor, to_location_id)
    if loc.id == item.current_location_id:
        raise ApiError(422, "VALIDATION_ERROR", "Item is already at this location")
    m = record_movement(db, actor, item, movement_type, loc.id, reason)
    audit(db, actor, "custody.movement", entity_type="item", entity_id=item.id,
          after={"type": movement_type, "to": loc.code, "movement_id": m.id}, reason=reason)
    return m, capacity_warning(db, loc)


def report_incident(db: Session, actor: Actor, item_id: uuid.UUID, type_: str, description: str,
                    stock_count_id: uuid.UUID | None = None) -> ItemIncident:
    item = get(db, actor, item_id, lock=True)
    if type_ not in ("MISSING", "DAMAGED", "OTHER"):
        raise ApiError(422, "VALIDATION_ERROR", "Incident type must be MISSING, DAMAGED or OTHER")
    inc = ItemIncident(branch_id=item.branch_id, item_id=item.id, type=type_, description=description,
                       reported_by=actor.user_id, item_status_before=item.status, stock_count_id=stock_count_id)
    db.add(inc)
    if type_ in ("MISSING", "DAMAGED") and item.status not in ("MISSING", "DAMAGED", "RELEASED", "DISPOSED", "RETURNED"):
        prev = transition(item, type_)
        record_movement(db, actor, item, "INCIDENT", item.current_location_id, description, "incident", None, prev)
    db.flush()
    audit(db, actor, "incident.report", entity_type="item", entity_id=item.id,
          after={"incident_id": str(inc.id), "type": type_}, reason=description)
    notifications.notify_permission(db, item.branch_id, "incident.resolve",
                                    "MISSING_ITEM" if type_ == "MISSING" else "DAMAGED_ITEM" if type_ == "DAMAGED" else "INVENTORY_INCIDENT",
                                    f"{type_.title()} item reported: {item.item_number}", description[:300],
                                    link=f"/items/{item.id}", severity="CRITICAL", dedupe_key=f"incident:{inc.id}")
    return inc


def resolve_incident(db: Session, actor: Actor, incident_id: uuid.UUID, resolution: str, notes: str) -> ItemIncident:
    inc = db.execute(select(ItemIncident).where(ItemIncident.id == incident_id).with_for_update()).scalar_one_or_none()
    if inc is None or inc.branch_id not in actor.branch_ids:
        raise not_found("Incident")
    if inc.status != "OPEN":
        raise invalid_state("Incident already resolved")
    if resolution not in ("FOUND", "NO_ISSUE", "DAMAGE_ACCEPTED", "COMPENSATED", "INSURANCE_CLAIM", "WRITTEN_OFF", "OTHER"):
        raise ApiError(422, "VALIDATION_ERROR", "Invalid resolution")
    item = get(db, actor, inc.item_id, lock=True)
    inc.status, inc.resolution, inc.resolution_notes = "RESOLVED", resolution, notes
    inc.resolved_by, inc.resolved_at = actor.user_id, datetime.now(timezone.utc)
    restore = inc.item_status_before
    if item.status in ("MISSING", "DAMAGED") and restore and resolution in ("FOUND", "NO_ISSUE", "DAMAGE_ACCEPTED"):
        prev = item.status
        item.status = restore
        item.row_version += 1
        record_movement(db, actor, item, "COUNT_CORRECTION", item.current_location_id, f"Incident resolved: {resolution}",
                        "incident", inc.id, prev)
    audit(db, actor, "incident.resolve", entity_type="item", entity_id=item.id,
          after={"incident_id": str(inc.id), "resolution": resolution, "item_status": item.status}, reason=notes)
    return inc


# ------------------------------------------------------------------------------------------------ stock counts


def open_count(db: Session, actor: Actor, scope: str, location_id: uuid.UUID | None) -> StockCount:
    if scope not in ("ALL", "LOCATION"):
        raise ApiError(422, "VALIDATION_ERROR", "Scope must be ALL or LOCATION")
    q = select(PawnItem).where(PawnItem.branch_id == actor.branch_id, PawnItem.current_location_id.is_not(None))
    if scope == "LOCATION":
        if not location_id:
            raise ApiError(422, "VALIDATION_ERROR", "Location required")
        loc = _location(db, actor, location_id)
        child_ids = [loc.id] + list(db.execute(select(StorageLocation.id).where(StorageLocation.parent_id == loc.id)).scalars())
        q = q.where(PawnItem.current_location_id.in_(child_ids))
    expected = [{"item_id": str(i.id), "item_number": i.item_number, "location_id": str(i.current_location_id)}
                for i in db.execute(q).scalars()]
    sc = StockCount(branch_id=actor.branch_id, count_number=next_number(db, actor.branch_id, "count", actor.business_date),
                    scope=scope, location_id=location_id, expected_snapshot=expected, opened_by=actor.user_id)
    db.add(sc)
    db.flush()
    audit(db, actor, "stock_count.open", entity_type="stock_count", entity_id=sc.id,
          after={"scope": scope, "expected": len(expected)})
    return sc


def record_scan(db: Session, actor: Actor, count_id: uuid.UUID, code: str, found_location_id: uuid.UUID) -> StockCountLine:
    sc = db.execute(select(StockCount).where(StockCount.id == count_id).with_for_update()).scalar_one_or_none()
    if sc is None or sc.branch_id not in actor.branch_ids:
        raise not_found("Stock count")
    if sc.status != "OPEN":
        raise invalid_state("Stock count is not open")
    loc = _location(db, actor, found_location_id)
    item = by_number(db, actor, code)
    expected = {e["item_id"]: e for e in sc.expected_snapshot}
    if item is None or str(item.id) not in expected:
        result = "UNEXPECTED"
        exp_loc = item.current_location_id if item else None
    else:
        exp_loc = uuid.UUID(expected[str(item.id)]["location_id"])
        result = "FOUND" if exp_loc == loc.id else "WRONG_LOCATION"
    if item is not None:
        existing = db.execute(select(StockCountLine).where(StockCountLine.count_id == sc.id,
                                                           StockCountLine.item_id == item.id)).scalar_one_or_none()
        if existing:
            existing.found_location_id, existing.result, existing.recorded_by = loc.id, result, actor.user_id
            return existing
    line = StockCountLine(count_id=sc.id, item_id=item.id if item else None, scanned_code=code.strip()[:60],
                          expected_location_id=exp_loc, found_location_id=loc.id, result=result, recorded_by=actor.user_id)
    db.add(line)
    db.flush()
    return line


def submit_count(db: Session, actor: Actor, count_id: uuid.UUID) -> StockCount:
    sc = db.execute(select(StockCount).where(StockCount.id == count_id).with_for_update()).scalar_one_or_none()
    if sc is None or sc.branch_id not in actor.branch_ids:
        raise not_found("Stock count")
    if sc.status != "OPEN":
        raise invalid_state("Stock count is not open")
    scanned = {str(x) for x in db.execute(select(StockCountLine.item_id).where(StockCountLine.count_id == sc.id,
                                                                               StockCountLine.item_id.is_not(None))).scalars()}
    for e in sc.expected_snapshot:
        if e["item_id"] not in scanned:
            db.add(StockCountLine(count_id=sc.id, item_id=uuid.UUID(e["item_id"]), scanned_code=None,
                                  expected_location_id=uuid.UUID(e["location_id"]), found_location_id=None,
                                  result="MISSING", recorded_by=actor.user_id))
    db.flush()
    counts = dict(db.execute(select(StockCountLine.result, func.count()).where(StockCountLine.count_id == sc.id)
                             .group_by(StockCountLine.result)).all())
    sc.status, sc.submitted_by, sc.submitted_at = "SUBMITTED", actor.user_id, datetime.now(timezone.utc)
    sc.variance_summary = {"expected": len(sc.expected_snapshot), **counts}
    audit(db, actor, "stock_count.submit", entity_type="stock_count", entity_id=sc.id, after=sc.variance_summary)
    notifications.notify_permission(db, sc.branch_id, "custody.count.approve", "INVENTORY_INCIDENT",
                                    f"Stock count {sc.count_number} awaiting sign-off", str(sc.variance_summary),
                                    link=f"/inventory/counts/{sc.id}", dedupe_key=f"count:{sc.id}")
    return sc


def close_count(db: Session, actor: Actor, count_id: uuid.UUID, notes: str | None) -> StockCount:
    """FR-INV-004: MANAGER sign-off; variances create incidents. Custody is never changed automatically."""
    sc = db.execute(select(StockCount).where(StockCount.id == count_id).with_for_update()).scalar_one_or_none()
    if sc is None or sc.branch_id not in actor.branch_ids:
        raise not_found("Stock count")
    if sc.status != "SUBMITTED":
        raise invalid_state("Stock count must be submitted before sign-off")
    if str(sc.opened_by) == str(actor.user_id) or str(sc.submitted_by) == str(actor.user_id):
        raise ApiError(403, "SELF_APPROVAL_NOT_ALLOWED", "Sign-off must be by a user other than the counter",
                       rule_id="BR-AUT-002")
    created = 0
    for line in db.execute(select(StockCountLine).where(StockCountLine.count_id == sc.id,
                                                        StockCountLine.result.in_(("MISSING", "WRONG_LOCATION")))).scalars():
        if line.item_id and not open_incident(db, line.item_id):
            report_incident(db, actor, line.item_id, "MISSING" if line.result == "MISSING" else "OTHER",
                            f"Stock count {sc.count_number}: {line.result.replace('_', ' ').lower()}", sc.id)
            created += 1
    sc.status, sc.closed_by, sc.closed_at = "CLOSED", actor.user_id, datetime.now(timezone.utc)
    sc.variance_summary = {**(sc.variance_summary or {}), "incidents_created": created, "sign_off_notes": notes}
    audit(db, actor, "stock_count.close", entity_type="stock_count", entity_id=sc.id, after=sc.variance_summary)
    return sc


def serialize(db: Session, actor: Actor, it: PawnItem, detail: bool = False) -> dict:
    cat = db.get(ItemCategory, it.category_id)
    loc = db.get(StorageLocation, it.current_location_id) if it.current_location_id else None
    contract = db.execute(select(PawnContract.id, PawnContract.contract_number, PawnContract.draft_number, PawnContract.status)
                          .join(ContractItem, ContractItem.contract_id == PawnContract.id)
                          .where(ContractItem.item_id == it.id, ContractItem.active.is_(True))).first()
    out = {
        "id": str(it.id), "item_number": it.item_number, "customer_id": str(it.customer_id),
        "category": {"id": str(cat.id), "code": cat.code, "name": cat.name_en, "min_photos": cat.min_photos},
        "description": it.description, "brand": it.brand, "model": it.model, "serial_number": it.serial_number,
        "quantity": it.quantity, "condition_grade": it.condition_grade, "currency": it.currency,
        "market_value": str(it.market_value), "assessed_value": str(it.assessed_value), "status": it.status,
        "location": {"id": str(loc.id), "code": loc.code, "name": loc.name} if loc else None,
        "seal_number": it.seal_number, "intake_confirmed": it.intake_confirmed_at is not None,
        "valuation_ok": valuation_ok(db, it), "row_version": it.row_version,
        "contract": {"id": str(contract[0]), "number": contract[1] or contract[2], "status": contract[3]} if contract else None,
        "created_at": it.created_at.isoformat() if it.created_at else None,
        "photo_count": photo_count(db, it.id),
    }
    if detail:
        out.update({"attributes": it.attributes, "identifying_marks": it.identifying_marks,
                    "condition_notes": it.condition_notes, "checklist": it.checklist, "accessories": it.accessories,
                    "valuation_basis": it.valuation_basis, "valuation_date": it.valuation_date.isoformat(),
                    "serial_duplicate_reason": it.serial_duplicate_reason,
                    "attribute_schema": cat.attribute_schema, "condition_checklist": cat.condition_checklist,
                    "photos": [{"id": str(p.id), "file_id": str(p.file_id), "stage": p.stage, "taken_at": p.taken_at.isoformat()}
                               for p in db.execute(select(ItemPhoto).where(ItemPhoto.item_id == it.id)
                                                   .order_by(ItemPhoto.taken_at)).scalars()],
                    "open_incident": bool(open_incident(db, it.id))})
    return out


def history(db: Session, actor: Actor, item_id: uuid.UUID) -> dict:
    """FR-INV-010: complete custody and disposition trail."""
    from app.models.auth import User
    from app.models.contracts import DisposalProceeds, ItemDisposal, ItemRelease
    item = get(db, actor, item_id)
    locs = {l.id: l.code for l in db.execute(select(StorageLocation)).scalars()}
    users = dict(db.execute(select(User.id, User.display_name)).all())
    moves = [{"id": m.id, "type": m.movement_type, "from": locs.get(m.from_location_id), "to": locs.get(m.to_location_id),
              "status_before": m.status_before, "status_after": m.status_after, "reason": m.reason,
              "by": users.get(m.performed_by), "at": m.occurred_at.isoformat()}
             for m in db.execute(select(ItemMovement).where(ItemMovement.item_id == item.id).order_by(ItemMovement.id)).scalars()]
    incidents = [{"id": str(i.id), "type": i.type, "status": i.status, "description": i.description,
                  "resolution": i.resolution, "resolution_notes": i.resolution_notes, "reported_by": users.get(i.reported_by),
                  "created_at": i.created_at.isoformat(), "resolved_at": i.resolved_at.isoformat() if i.resolved_at else None}
                 for i in db.execute(select(ItemIncident).where(ItemIncident.item_id == item.id)
                                     .order_by(ItemIncident.created_at)).scalars()]
    appraisals = [{"stage": a.stage, "condition_grade": a.condition_grade, "condition_notes": a.condition_notes,
                   "market_value": str(a.market_value) if a.market_value is not None else None,
                   "assessed_value": str(a.assessed_value) if a.assessed_value is not None else None,
                   "by": users.get(a.appraised_by), "at": a.created_at.isoformat()}
                  for a in db.execute(select(ItemAppraisal).where(ItemAppraisal.item_id == item.id)
                                      .order_by(ItemAppraisal.created_at)).scalars()]
    counts = [{"count_id": str(l.count_id), "result": l.result, "at": l.recorded_at.isoformat()}
              for l in db.execute(select(StockCountLine).where(StockCountLine.item_id == item.id)).scalars()]
    contract_ids = list(db.execute(select(ContractItem.contract_id).where(ContractItem.item_id == item.id)).scalars())
    releases = [{"release_number": r.release_number, "released_at": r.released_at.isoformat(), "recipient": r.recipient_name,
                 "exception": r.is_exception, "reversed": r.reversed}
                for r in db.execute(select(ItemRelease).where(ItemRelease.contract_id.in_(contract_ids))).scalars()] if contract_ids else []
    disposal = db.execute(select(ItemDisposal).where(ItemDisposal.item_id == item.id)).scalar_one_or_none()
    disp = None
    if disposal:
        pr = db.execute(select(DisposalProceeds).where(DisposalProceeds.item_disposal_id == disposal.id)).scalar_one_or_none()
        disp = {"disposal_number": disposal.disposal_number, "method": disposal.method, "disposed_at": disposal.disposed_at.isoformat(),
                "sale_price": str(disposal.sale_price), "costs": str(disposal.costs),
                "proceeds": str(pr.amount) if pr else None, "surplus_deficit": str(pr.surplus_deficit) if pr else None}
    return {"item": serialize(db, actor, item), "movements": moves, "incidents": incidents, "appraisals": appraisals,
            "counts": counts, "releases": releases, "disposal": disp}


def search(actor: Actor, q: str | None, status: str | None, location_id, category_id, customer_id):
    stmt = select(PawnItem).where(PawnItem.branch_id.in_(actor.branch_ids))
    if q:
        stmt = stmt.where(or_(PawnItem.item_number.ilike(f"%{q}%"), PawnItem.serial_number.ilike(f"%{q}%"),
                              PawnItem.description.ilike(f"%{q}%"), PawnItem.brand.ilike(f"%{q}%")))
    if status:
        stmt = stmt.where(PawnItem.status.in_(status.split(",")))
    if location_id:
        stmt = stmt.where(PawnItem.current_location_id == location_id)
    if category_id:
        stmt = stmt.where(PawnItem.category_id == category_id)
    if customer_id:
        stmt = stmt.where(PawnItem.customer_id == customer_id)
    return stmt


def _exec_valuation(db: Session, actor: Actor, req) -> dict:
    return {"item_id": str(req.entity_id)}


approvals.register("VALUATION_EXCEPTION", _exec_valuation, link=lambda r: f"/items/{r.entity_id}")
