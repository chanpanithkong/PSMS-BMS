"""/customers (SRS §9.2.3)."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.common import PageParams, Strict, paginate
from app.core.audit import audit
from app.core.context import Actor
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import ApiError, not_found
from app.models.customers import Customer, CustomerDocument, StoredFile
from app.services import customers as svc
from app.services import files as files_svc

router = APIRouter(prefix="/customers", tags=["Customers"])


class ContactIn(Strict):
    type: str = "MOBILE"
    value: str = Field(min_length=3, max_length=200)
    is_primary: bool = False
    consent_sms: bool = False
    consent_email: bool = False


class IdentIn(Strict):
    id_type: str = Field(min_length=2, max_length=40)
    id_number: str = Field(min_length=3, max_length=40)
    issuer: str | None = Field(default=None, max_length=120)
    issue_date: date | None = None
    expiry_date: date | None = None
    verified: bool = False
    verification_method: str | None = Field(default=None, max_length=60)
    is_primary: bool = False


class CustomerIn(Strict):
    full_name_en: str = Field(min_length=1, max_length=200)
    full_name_km: str | None = Field(default=None, max_length=200)
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, max_length=20)
    nationality: str | None = Field(default=None, max_length=60)
    address: str | None = Field(default=None, max_length=1000)
    occupation: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)
    preferred_language: str = Field(default="en", pattern="^(en|km)$")
    contacts: list[ContactIn] = Field(min_length=1)
    identifications: list[IdentIn] = []
    duplicate_override_reason: str | None = Field(default=None, max_length=500)
    confirm_possible_duplicate_reason: str | None = Field(default=None, max_length=500)


class CustomerPatch(Strict):
    row_version: int
    full_name_en: str | None = Field(default=None, max_length=200)
    full_name_km: str | None = Field(default=None, max_length=200)
    date_of_birth: date | None = None
    gender: str | None = None
    nationality: str | None = None
    address: str | None = None
    occupation: str | None = None
    notes: str | None = None
    preferred_language: str | None = Field(default=None, pattern="^(en|km)$")
    contacts: list[ContactIn] | None = None


class StatusIn(Strict):
    status: str
    reason: str = Field(min_length=3, max_length=500)


class RevealIn(Strict):
    reason: str = Field(min_length=3, max_length=500)


class VerifyIn(Strict):
    verification_method: str = Field(min_length=2, max_length=60)


class AddIdentIn(IdentIn):
    duplicate_override_reason: str | None = None


@router.get("")
def search(q: str | None = Query(None, max_length=100), status: str | None = None, id_number: str | None = None,
           params: PageParams = Depends(), actor: Actor = Depends(require("customer.view")), db: Session = Depends(get_db, scope="function")):
    stmt = svc.search(db, actor, q, status, id_number)
    return paginate(db, stmt, params, lambda c: svc.serialize(db, actor, c),
                    {"customer_number": Customer.customer_number, "full_name_en": Customer.full_name_en,
                     "created_at": Customer.created_at}, Customer.created_at.desc())


@router.post("", status_code=201)
def register(body: CustomerIn, actor: Actor = Depends(require("customer.create")), db: Session = Depends(get_db, scope="function")):
    data = body.model_dump(exclude={"contacts", "identifications", "duplicate_override_reason",
                                    "confirm_possible_duplicate_reason"})
    c = svc.register(db, actor, data, [x.model_dump() for x in body.contacts],
                     [x.model_dump() for x in body.identifications], body.duplicate_override_reason,
                     body.confirm_possible_duplicate_reason)
    return svc.serialize(db, actor, c, detail=True)


@router.get("/{customer_id}")
def profile(customer_id: uuid.UUID, actor: Actor = Depends(require("customer.view")), db: Session = Depends(get_db, scope="function")):
    return svc.serialize(db, actor, svc.get(db, actor, customer_id), detail=True)


@router.patch("/{customer_id}")
def update(customer_id: uuid.UUID, body: CustomerPatch, actor: Actor = Depends(require("customer.edit")),
           db: Session = Depends(get_db, scope="function")):
    changes = body.model_dump(exclude={"row_version", "contacts"}, exclude_unset=True)
    c = svc.update(db, actor, customer_id, changes, body.row_version,
                   [x.model_dump() for x in body.contacts] if body.contacts is not None else None)
    return svc.serialize(db, actor, c, detail=True)


@router.post("/{customer_id}/status")
def set_status(customer_id: uuid.UUID, body: StatusIn, actor: Actor = Depends(require("customer.status.manage")),
               db: Session = Depends(get_db, scope="function")):
    return svc.serialize(db, actor, svc.set_status(db, actor, customer_id, body.status, body.reason), detail=True)


@router.post("/{customer_id}/identifications", status_code=201)
def add_ident(customer_id: uuid.UUID, body: AddIdentIn, actor: Actor = Depends(require("customer.edit")),
              db: Session = Depends(get_db, scope="function")):
    data = body.model_dump(exclude={"duplicate_override_reason"})
    if data.get("verified") and not actor.can("customer.id.view"):
        raise ApiError(403, "PERMISSION_DENIED", "Verifying identification requires customer.id.view")
    svc.add_identification(db, actor, customer_id, data, body.duplicate_override_reason)
    return svc.serialize(db, actor, svc.get(db, actor, customer_id), detail=True)


@router.post("/{customer_id}/identifications/{ident_id}/verify")
def verify_ident(customer_id: uuid.UUID, ident_id: uuid.UUID, body: VerifyIn,
                 actor: Actor = Depends(require("customer.id.view", "customer.edit")), db: Session = Depends(get_db, scope="function")):
    svc.verify_identification(db, actor, customer_id, ident_id, body.verification_method)
    return svc.serialize(db, actor, svc.get(db, actor, customer_id), detail=True)


@router.post("/{customer_id}/identifications/{ident_id}/reveal")
def reveal(customer_id: uuid.UUID, ident_id: uuid.UUID, body: RevealIn,
           actor: Actor = Depends(require("customer.id.view")), db: Session = Depends(get_db, scope="function")):
    return {"id_number": svc.reveal_identification(db, actor, customer_id, ident_id, body.reason)}


@router.post("/{customer_id}/documents", status_code=201)
async def upload_document(customer_id: uuid.UUID, file: UploadFile = File(...), doc_type: str = Form(..., max_length=40),
                          is_sensitive: bool = Form(True), retention_category: str | None = Form(None),
                          actor: Actor = Depends(require("customer.edit")), db: Session = Depends(get_db, scope="function")):
    from app.core.errors import rule
    from app.services import settings as settings_svc
    c = svc.get(db, actor, customer_id)
    photo = doc_type.upper() == "PHOTO"
    if photo and settings_svc.get(db, "customer.photo_permitted") is not True:
        raise rule("FR-CUS-010", "Customer photographs are not permitted by policy (OQ-13)")
    data = await file.read()
    f = files_svc.store_upload(db, actor, data, file.filename,
                               ("image/jpeg", "image/png") if photo else ("application/pdf", "image/jpeg", "image/png"))
    is_sensitive = True if photo else is_sensitive
    doc = CustomerDocument(customer_id=c.id, file_id=f.id, doc_type=doc_type.upper(), is_sensitive=is_sensitive,
                           retention_category=retention_category, uploaded_by=actor.user_id)
    db.add(doc)
    db.flush()
    audit(db, actor, "customer.document.upload", entity_type="customer", entity_id=c.id,
          after={"document_id": str(doc.id), "doc_type": doc.doc_type, "size": f.size_bytes, "sha256": f.sha256})
    return {"id": str(doc.id), "file_id": str(f.id), "doc_type": doc.doc_type}


@router.get("/{customer_id}/documents/{doc_id}/file")
def download_document(customer_id: uuid.UUID, doc_id: uuid.UUID, actor: Actor = Depends(require("customer.view")),
                      db: Session = Depends(get_db, scope="function")):
    c = svc.get(db, actor, customer_id)
    doc = db.get(CustomerDocument, doc_id)
    if doc is None or doc.customer_id != c.id:
        raise not_found("Document")
    if doc.is_sensitive and not actor.can("customer.id.view"):
        raise ApiError(403, "PERMISSION_DENIED", "Sensitive documents require customer.id.view")
    f = db.get(StoredFile, doc.file_id)
    audit(db, actor, "customer.document.download", entity_type="customer", entity_id=c.id,
          after={"document_id": str(doc.id), "sensitive": doc.is_sensitive})
    return Response(files_svc.read(f), media_type=f.content_type,
                    headers={"Content-Disposition": f'inline; filename="{doc.doc_type.lower()}{f.storage_key[-4:]}"',
                             "Cache-Control": "no-store"})


@router.get("/{customer_id}/history")
def history(customer_id: uuid.UUID, actor: Actor = Depends(require("customer.view", "contract.view")),
            db: Session = Depends(get_db, scope="function")):
    from app.services import contracts as contracts_svc
    c = svc.get(db, actor, customer_id)
    return contracts_svc.customer_overview(db, actor, c)
