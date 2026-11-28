"""/items, /item-categories, /storage-locations, /incidents, /stock-counts (SRS §9.2.4)."""
import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.common import PageParams, Strict, paginate, row
from app.core.audit import audit, snapshot
from app.core.context import Actor
from app.core.db import get_db
from app.core.deps import authenticated, require
from app.core.errors import ApiError, not_found
from app.core.money import DecimalStr
from app.models.config import ItemCategory, StorageLocation
from app.models.customers import StoredFile
from app.models.items import ItemIncident, ItemPhoto, PawnItem, StockCount, StockCountLine
from app.services import files as files_svc
from app.services import items as svc

router = APIRouter(tags=["Items and Inventory"])


# ------------------------------------------------------------------------------------------------ categories


class AttrDef(Strict):
    key: str
    label: str | None = None
    type: str = "text"
    required: bool = False
    options: list[str] = []
    unit: str | None = None


class CategoryIn(Strict):
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9_]+$")
    name_en: str = Field(min_length=1, max_length=200)
    name_km: str | None = None
    parent_id: uuid.UUID | None = None
    attribute_schema: list[AttrDef] = []
    condition_checklist: list[str] = []
    max_ltv: DecimalStr | None = None
    min_photos: int = Field(default=0, ge=0, le=20)
    is_active: bool | None = None


def _cat(c: ItemCategory) -> dict:
    return row(c, ["id", "code", "name_en", "name_km", "parent_id", "attribute_schema", "condition_checklist", "max_ltv",
                   "min_photos", "is_active", "is_illustrative"])


@router.get("/item-categories")
def categories(include_inactive: bool = False, actor: Actor = Depends(require("item.view")), db: Session = Depends(get_db, scope="function")):
    q = select(ItemCategory).order_by(ItemCategory.name_en)
    if not include_inactive:
        q = q.where(ItemCategory.is_active.is_(True))
    return [_cat(c) for c in db.execute(q).scalars()]


@router.post("/item-categories", status_code=201)
def create_category(body: CategoryIn, actor: Actor = Depends(require("item.category.manage")), db: Session = Depends(get_db, scope="function")):
    data = body.model_dump()
    data["attribute_schema"] = [a for a in data["attribute_schema"]]
    return _cat(svc.save_category(db, actor, data))


@router.put("/item-categories/{category_id}")
def update_category(category_id: uuid.UUID, body: CategoryIn, actor: Actor = Depends(require("item.category.manage")),
                    db: Session = Depends(get_db, scope="function")):
    return _cat(svc.save_category(db, actor, body.model_dump(), category_id))


# ------------------------------------------------------------------------------------------------ locations


class LocationIn(Strict):
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=200)
    type: str = Field(pattern="^(VAULT|SAFE|SHELF|BIN)$")
    parent_id: uuid.UUID | None = None
    capacity: int | None = Field(default=None, ge=1)
    is_active: bool = True


def _loc(db: Session, l: StorageLocation) -> dict:
    n = db.execute(select(func.count()).where(PawnItem.current_location_id == l.id)).scalar()
    return row(l, ["id", "code", "name", "type", "parent_id", "capacity", "is_active"], item_count=n)


def _check_parent(db: Session, actor: Actor, parent_id: uuid.UUID | None, self_id: uuid.UUID | None = None) -> None:
    """FR-ITM-008: the parent is an active location of the same branch and never the location itself or one of its
    descendants (the hierarchy stays a tree)."""
    if parent_id is None:
        return
    p = db.get(StorageLocation, parent_id)
    if p is None or p.branch_id not in actor.branch_ids:
        raise ApiError(422, "VALIDATION_ERROR", "Parent location not found",
                       errors=[{"field": "parent_id", "message": "Unknown location"}])
    if not p.is_active:
        raise ApiError(422, "VALIDATION_ERROR", f"Parent location {p.code} is inactive",
                       errors=[{"field": "parent_id", "message": "Inactive"}])
    seen, cur = set(), p
    while cur is not None and cur.id not in seen:
        if self_id is not None and cur.id == self_id:
            raise ApiError(422, "VALIDATION_ERROR", "A location cannot be placed inside itself or one of its sub-locations",
                           errors=[{"field": "parent_id", "message": "Would create a loop"}], rule_id="FR-ITM-008")
        seen.add(cur.id)
        cur = db.get(StorageLocation, cur.parent_id) if cur.parent_id else None


@router.get("/storage-locations")
def locations(actor: Actor = Depends(require("item.view")), db: Session = Depends(get_db, scope="function")):
    return [_loc(db, l) for l in db.execute(select(StorageLocation).where(StorageLocation.branch_id.in_(actor.branch_ids))
                                            .order_by(StorageLocation.code)).scalars()]


@router.post("/storage-locations", status_code=201)
def create_location(body: LocationIn, actor: Actor = Depends(require("custody.manage")), db: Session = Depends(get_db, scope="function")):
    if db.execute(select(StorageLocation.id).where(StorageLocation.branch_id == actor.branch_id,
                                                   StorageLocation.code == body.code)).first():
        raise ApiError(409, "CONFLICT", "Location code already exists")
    _check_parent(db, actor, body.parent_id)
    l = StorageLocation(branch_id=actor.branch_id, **body.model_dump())
    db.add(l)
    db.flush()
    audit(db, actor, "location.create", entity_type="storage_location", entity_id=l.id, after=snapshot(l))
    return _loc(db, l)


@router.put("/storage-locations/{location_id}")
def update_location(location_id: uuid.UUID, body: LocationIn, actor: Actor = Depends(require("custody.manage")),
                    db: Session = Depends(get_db, scope="function")):
    l = db.get(StorageLocation, location_id)
    if l is None or l.branch_id not in actor.branch_ids:
        raise not_found("Location")
    before = snapshot(l)
    if not body.is_active and db.execute(select(PawnItem.id).where(PawnItem.current_location_id == l.id)).first():
        raise ApiError(409, "INVALID_STATE", "Location still holds items; move them before deactivating")
    if not body.is_active and db.execute(select(StorageLocation.id).where(StorageLocation.parent_id == l.id,
                                                                          StorageLocation.is_active.is_(True))).first():
        raise ApiError(409, "INVALID_STATE", "Location has active sub-locations; deactivate or move them first")
    if body.code != l.code and db.execute(select(StorageLocation.id).where(
            StorageLocation.branch_id == l.branch_id, StorageLocation.code == body.code)).first():
        raise ApiError(409, "CONFLICT", "Location code already exists")
    _check_parent(db, actor, body.parent_id, l.id)
    for k, v in body.model_dump().items():
        setattr(l, k, v)
    audit(db, actor, "location.update", entity_type="storage_location", entity_id=l.id, before=before, after=snapshot(l))
    return _loc(db, l)


# ------------------------------------------------------------------------------------------------ items


class ItemIn(Strict):
    customer_id: uuid.UUID
    category_id: uuid.UUID
    description: str = Field(min_length=2, max_length=2000)
    brand: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    serial_number: str | None = Field(default=None, max_length=100)
    serial_duplicate_reason: str | None = Field(default=None, max_length=500)
    quantity: int = Field(default=1, ge=1, le=10000)
    attributes: dict = {}
    identifying_marks: str | None = Field(default=None, max_length=1000)
    condition_grade: str
    condition_notes: str | None = Field(default=None, max_length=2000)
    checklist: dict = {}
    accessories: str | None = Field(default=None, max_length=1000)
    currency: str = Field(min_length=3, max_length=3)
    market_value: DecimalStr
    assessed_value: DecimalStr
    valuation_basis: str = Field(min_length=2, max_length=1000)
    valuation_date: date | None = None
    valuation_exception_reason: str | None = Field(default=None, max_length=500)


class ItemPatch(Strict):
    row_version: int
    description: str | None = None
    brand: str | None = None
    model: str | None = None
    quantity: int | None = Field(default=None, ge=1)
    attributes: dict | None = None
    identifying_marks: str | None = None
    condition_grade: str | None = None
    condition_notes: str | None = None
    checklist: dict | None = None
    accessories: str | None = None
    market_value: DecimalStr | None = None
    assessed_value: DecimalStr | None = None
    valuation_basis: str | None = None


@router.get("/items")
def list_items(q: str | None = Query(None, max_length=100), status: str | None = None,
               location_id: uuid.UUID | None = None, category_id: uuid.UUID | None = None,
               customer_id: uuid.UUID | None = None, awaiting_intake: bool = False, params: PageParams = Depends(),
               actor: Actor = Depends(require("item.view")), db: Session = Depends(get_db, scope="function")):
    stmt = svc.search(actor, q, status, location_id, category_id, customer_id)
    if awaiting_intake:
        stmt = stmt.where(PawnItem.status == "IN_CUSTODY", PawnItem.intake_confirmed_at.is_(None))
    return paginate(db, stmt, params, lambda i: svc.serialize(db, actor, i),
                    {"item_number": PawnItem.item_number, "created_at": PawnItem.created_at,
                     "assessed_value": PawnItem.assessed_value}, PawnItem.created_at.desc())


@router.post("/items", status_code=201)
def register_item(body: ItemIn, actor: Actor = Depends(require("item.create")), db: Session = Depends(get_db, scope="function")):
    return svc.serialize(db, actor, svc.register(db, actor, body.model_dump()), detail=True)


@router.get("/items/{item_id}")
def get_item(item_id: uuid.UUID, actor: Actor = Depends(require("item.view")), db: Session = Depends(get_db, scope="function")):
    return svc.serialize(db, actor, svc.get(db, actor, item_id), detail=True)


@router.patch("/items/{item_id}")
def update_item(item_id: uuid.UUID, body: ItemPatch, actor: Actor = Depends(require("item.edit")),
                db: Session = Depends(get_db, scope="function")):
    changes = body.model_dump(exclude={"row_version"}, exclude_unset=True)
    return svc.serialize(db, actor, svc.update_draft(db, actor, item_id, changes, body.row_version), detail=True)


class ObservationIn(Strict):
    notes: str = Field(min_length=2, max_length=2000)
    condition_grade: str | None = None


@router.post("/items/{item_id}/observations", status_code=201)
def observation(item_id: uuid.UUID, body: ObservationIn,
                actor: Actor = Depends(require("item.edit", "custody.manage", any_of=True)), db: Session = Depends(get_db, scope="function")):
    svc.add_observation(db, actor, item_id, body.notes, body.condition_grade)
    return {"ok": True}


@router.post("/items/{item_id}/photos", status_code=201)
async def add_photo(item_id: uuid.UUID, file: UploadFile = File(...), stage: str = Form("INTAKE"),
                    actor: Actor = Depends(require("item.edit", "custody.manage", any_of=True)), db: Session = Depends(get_db, scope="function")):
    if stage not in ("INTAKE", "CUSTODY", "RELEASE", "INCIDENT", "DISPOSAL"):
        raise ApiError(422, "VALIDATION_ERROR", "Invalid photo stage")
    svc.get(db, actor, item_id)
    data = await file.read()
    f = files_svc.store_upload(db, actor, data, file.filename, ("image/jpeg", "image/png"))
    p = svc.add_photo(db, actor, item_id, f.id, stage)
    return {"id": str(p.id), "file_id": str(f.id), "stage": stage}


@router.get("/items/{item_id}/photos/{photo_id}")
def photo(item_id: uuid.UUID, photo_id: uuid.UUID, actor: Actor = Depends(require("item.view")), db: Session = Depends(get_db, scope="function")):
    svc.get(db, actor, item_id)
    p = db.get(ItemPhoto, photo_id)
    if p is None or p.item_id != item_id:
        raise not_found("Photo")
    f = db.get(StoredFile, p.file_id)
    return Response(files_svc.read(f), media_type=f.content_type, headers={"Cache-Control": "private, max-age=300"})


@router.get("/items/{item_id}/history")
def item_history(item_id: uuid.UUID, actor: Actor = Depends(require("item.view")), db: Session = Depends(get_db, scope="function")):
    return svc.history(db, actor, item_id)


@router.get("/items/{item_id}/label")
def item_label(item_id: uuid.UUID, actor: Actor = Depends(require("item.view")), db: Session = Depends(get_db, scope="function")):
    """FR-ITM-011: label encodes only the item number (no customer data)."""
    from app.documents.render import barcode_svg
    it = svc.get(db, actor, item_id)
    return Response(barcode_svg(it.item_number), media_type="image/svg+xml")


class IntakeIn(Strict):
    location_id: uuid.UUID
    seal_number: str | None = Field(default=None, max_length=50)
    notes: str | None = Field(default=None, max_length=500)


@router.post("/items/{item_id}/intake")
def intake(item_id: uuid.UUID, body: IntakeIn, actor: Actor = Depends(require("custody.manage")), db: Session = Depends(get_db, scope="function")):
    item, warning = svc.confirm_intake(db, actor, item_id, body.location_id, body.seal_number, body.notes)
    return {**svc.serialize(db, actor, item), "warning": warning}


class MoveIn(Strict):
    movement_type: str = Field(pattern="^(TRANSFER|RETRIEVE|RETURN_TO_LOCATION)$")
    to_location_id: uuid.UUID
    reason: str = Field(min_length=2, max_length=500)


@router.post("/items/{item_id}/movements", status_code=201)
def move(item_id: uuid.UUID, body: MoveIn, actor: Actor = Depends(require("custody.manage")), db: Session = Depends(get_db, scope="function")):
    m, warning = svc.move(db, actor, item_id, body.movement_type, body.to_location_id, body.reason)
    return {"movement_id": m.id, "warning": warning, "item": svc.serialize(db, actor, svc.get(db, actor, item_id))}


@router.get("/movements")
def movements(item_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
              movement_type: str | None = None, params: PageParams = Depends(),
              actor: Actor = Depends(require("item.view")), db: Session = Depends(get_db, scope="function")):
    from datetime import datetime, time, timedelta, timezone
    from app.models.auth import User
    from app.models.items import ItemMovement
    stmt = (select(ItemMovement, PawnItem.item_number, User.display_name)
            .join(PawnItem, PawnItem.id == ItemMovement.item_id).join(User, User.id == ItemMovement.performed_by)
            .where(PawnItem.branch_id.in_(actor.branch_ids)))
    if item_id:
        stmt = stmt.where(ItemMovement.item_id == item_id)
    if movement_type:
        stmt = stmt.where(ItemMovement.movement_type == movement_type)
    if date_from:
        stmt = stmt.where(ItemMovement.occurred_at >= datetime.combine(date_from, time.min, timezone.utc))
    if date_to:
        stmt = stmt.where(ItemMovement.occurred_at < datetime.combine(date_to + timedelta(days=1), time.min, timezone.utc))
    locs = {l.id: l.code for l in db.execute(select(StorageLocation)).scalars()}

    def ser(r):
        m, num, name = r
        return {"id": m.id, "item_id": str(m.item_id), "item_number": num, "type": m.movement_type,
                "from": locs.get(m.from_location_id), "to": locs.get(m.to_location_id), "reason": m.reason,
                "status_before": m.status_before, "status_after": m.status_after, "by": name,
                "at": m.occurred_at.isoformat()}
    return paginate(db, stmt, params, ser, None, ItemMovement.id.desc())


# ------------------------------------------------------------------------------------------------ incidents


class IncidentIn(Strict):
    type: str = Field(pattern="^(MISSING|DAMAGED|OTHER)$")
    description: str = Field(min_length=3, max_length=2000)


class ResolveIn(Strict):
    resolution: str
    notes: str = Field(min_length=3, max_length=2000)


def _inc(db, i: ItemIncident) -> dict:
    it = db.get(PawnItem, i.item_id)
    return row(i, ["id", "item_id", "type", "description", "status", "resolution", "resolution_notes", "created_at",
                   "resolved_at", "item_status_before"], item_number=it.item_number, item_status=it.status)


@router.post("/items/{item_id}/incidents", status_code=201)
def report(item_id: uuid.UUID, body: IncidentIn, actor: Actor = Depends(require("custody.manage")), db: Session = Depends(get_db, scope="function")):
    return _inc(db, svc.report_incident(db, actor, item_id, body.type, body.description))


@router.get("/incidents")
def incidents(status: str | None = None, params: PageParams = Depends(), actor: Actor = Depends(require("item.view")),
              db: Session = Depends(get_db, scope="function")):
    stmt = select(ItemIncident).where(ItemIncident.branch_id.in_(actor.branch_ids))
    if status:
        stmt = stmt.where(ItemIncident.status == status)
    return paginate(db, stmt, params, lambda i: _inc(db, i), None, ItemIncident.created_at.desc())


@router.post("/incidents/{incident_id}/resolve")
def resolve(incident_id: uuid.UUID, body: ResolveIn, actor: Actor = Depends(require("incident.resolve")),
            db: Session = Depends(get_db, scope="function")):
    return _inc(db, svc.resolve_incident(db, actor, incident_id, body.resolution, body.notes))


# ------------------------------------------------------------------------------------------------ stock counts


class CountIn(Strict):
    scope: str = Field(pattern="^(ALL|LOCATION)$")
    location_id: uuid.UUID | None = None


class ScanIn(Strict):
    code: str = Field(min_length=1, max_length=60)
    found_location_id: uuid.UUID


class CloseCountIn(Strict):
    notes: str | None = Field(default=None, max_length=1000)


def _count(db: Session, sc: StockCount, lines: bool = False) -> dict:
    out = row(sc, ["id", "count_number", "scope", "location_id", "status", "opened_by", "submitted_at", "closed_at",
                   "variance_summary", "created_at"], expected=len(sc.expected_snapshot))
    if lines:
        items = {i.id: i.item_number for i in db.execute(select(PawnItem).where(
            PawnItem.id.in_([uuid.UUID(e["item_id"]) for e in sc.expected_snapshot] or [uuid.uuid4()]))).scalars()}
        locs = {l.id: l.code for l in db.execute(select(StorageLocation)).scalars()}
        out["lines"] = [{"id": str(l.id), "item_id": str(l.item_id) if l.item_id else None,
                         "item_number": items.get(l.item_id) or l.scanned_code, "result": l.result,
                         "expected_location": locs.get(l.expected_location_id), "found_location": locs.get(l.found_location_id)}
                        for l in db.execute(select(StockCountLine).where(StockCountLine.count_id == sc.id)
                                            .order_by(StockCountLine.recorded_at)).scalars()]
        out["expected_items"] = [{"item_number": e["item_number"], "location": locs.get(uuid.UUID(e["location_id"]))}
                                 for e in sc.expected_snapshot]
    return out


@router.get("/stock-counts")
def counts(params: PageParams = Depends(), actor: Actor = Depends(require("item.view")), db: Session = Depends(get_db, scope="function")):
    stmt = select(StockCount).where(StockCount.branch_id.in_(actor.branch_ids))
    return paginate(db, stmt, params, lambda s: _count(db, s), None, StockCount.created_at.desc())


@router.post("/stock-counts", status_code=201)
def open_count(body: CountIn, actor: Actor = Depends(require("custody.count")), db: Session = Depends(get_db, scope="function")):
    return _count(db, svc.open_count(db, actor, body.scope, body.location_id), True)


@router.get("/stock-counts/{count_id}")
def get_count(count_id: uuid.UUID, actor: Actor = Depends(require("item.view")), db: Session = Depends(get_db, scope="function")):
    sc = db.get(StockCount, count_id)
    if sc is None or sc.branch_id not in actor.branch_ids:
        raise not_found("Stock count")
    return _count(db, sc, True)


@router.post("/stock-counts/{count_id}/lines", status_code=201)
def scan(count_id: uuid.UUID, body: ScanIn, actor: Actor = Depends(require("custody.count")), db: Session = Depends(get_db, scope="function")):
    line = svc.record_scan(db, actor, count_id, body.code, body.found_location_id)
    return {"result": line.result, "count": _count(db, db.get(StockCount, count_id), True)}


@router.post("/stock-counts/{count_id}/submit")
def submit(count_id: uuid.UUID, actor: Actor = Depends(require("custody.count")), db: Session = Depends(get_db, scope="function")):
    return _count(db, svc.submit_count(db, actor, count_id), True)


@router.post("/stock-counts/{count_id}/close")
def close(count_id: uuid.UUID, body: CloseCountIn, actor: Actor = Depends(require("custody.count.approve")),
          db: Session = Depends(get_db, scope="function")):
    return _count(db, svc.close_count(db, actor, count_id, body.notes), True)
