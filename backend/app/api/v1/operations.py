"""Maturity/overdue, forfeiture & disposal, cashier, documents, search, dashboard, jobs, calendar, templates
(SRS §9.2.10–9.2.13)."""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.v1.common import PageParams, Strict, paginate, row
from app.core import idempotency as idem
from app.core.audit import audit
from app.core.context import Actor
from app.core.db import get_db
from app.core.deps import authenticated, idempotency_key, require
from app.core.errors import ApiError, not_found
from app.core.money import DecimalStr, ZERO
from app.models.auth import User
from app.models.cash import CashierSession, CashMovement, CashReconciliation, CashTransfer
from app.models.config import CashDrawer, DocumentTemplate, Holiday
from app.models.contracts import (ContractItem, CustomerNotice, DisposalApproval, DisposalProceeds, ForfeitureReview,
                                  ItemDisposal, PawnContract)
from app.models.customers import ContactLog, Customer, CustomerContact
from app.models.items import PawnItem
from app.models.system import DailyEvaluation, DocumentRecord
from app.services import cash as cash_svc
from app.services import collections as col_svc
from app.services import contracts as contracts_svc
from app.services import customers as customers_svc
from app.services import forfeiture as forf_svc
from app.services import items as items_svc

router = APIRouter()


class ReasonIn(Strict):
    reason: str = Field(min_length=3, max_length=1000)


# ------------------------------------------------------------------------------------------------ maturity / overdue


@router.get("/collections/maturing", tags=["Maturity and Overdue"])
def maturing(days: int = Query(7, ge=0, le=90), params: PageParams = Depends(),
             actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    return paginate(db, col_svc.maturing_query(actor, days), params, lambda c: col_svc.collection_row(db, actor, c))


@router.get("/collections/overdue", tags=["Maturity and Overdue"])
def overdue(min_days: int | None = Query(None, ge=0), max_days: int | None = Query(None, ge=0), include_grace: bool = False,
            params: PageParams = Depends(), actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    return paginate(db, col_svc.overdue_query(actor, min_days, max_days, include_grace), params,
                    lambda c: col_svc.collection_row(db, actor, c))


class ContactIn(Strict):
    channel: str = Field(pattern="^(PHONE|SMS|VISIT|LETTER|EMAIL|OTHER)$")
    outcome: str = Field(min_length=2, max_length=40)
    notes: str | None = Field(default=None, max_length=2000)


@router.post("/contracts/{contract_id}/contact-logs", status_code=201, tags=["Maturity and Overdue"])
def contact(contract_id: uuid.UUID, body: ContactIn, actor: Actor = Depends(require("collections.record")),
            db: Session = Depends(get_db, scope="function")):
    log = col_svc.log_contact(db, actor, contract_id, body.channel, body.outcome, body.notes)
    return row(log, ["id", "channel", "outcome", "notes", "contacted_at"])


@router.get("/contact-logs", tags=["Maturity and Overdue"])
def contact_logs(contract_id: uuid.UUID | None = None, customer_id: uuid.UUID | None = None, params: PageParams = Depends(),
                 actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    stmt = select(ContactLog).where(ContactLog.branch_id.in_(actor.branch_ids))
    if contract_id:
        stmt = stmt.where(ContactLog.contract_id == contract_id)
    if customer_id:
        stmt = stmt.where(ContactLog.customer_id == customer_id)
    users = dict(db.execute(select(User.id, User.display_name)).all())

    def ser(l):
        c = db.get(PawnContract, l.contract_id) if l.contract_id else None
        return row(l, ["id", "contract_id", "customer_id", "channel", "outcome", "notes", "contacted_at"],
                   user=users.get(l.user_id), contract_number=c.contract_number if c else None)
    return paginate(db, stmt, params, ser, None, ContactLog.contacted_at.desc())


class NoticeIn(Strict):
    notice_type: str = Field(pattern="^(MATURITY|OVERDUE|FINAL_PRE_FORFEITURE|OTHER)$")
    delivery_method: str = Field(pattern="^(HAND|POST|SMS|EMAIL|PHONE|OTHER)$")
    recipient: str | None = Field(default=None, max_length=200)
    delivered: bool = False
    delivery_evidence: str | None = Field(default=None, max_length=1000)
    language: str = Field(default="en", pattern="^(en|km)$")


def _notice(db, n: CustomerNotice) -> dict:
    c = db.get(PawnContract, n.contract_id)
    return row(n, ["id", "contract_id", "notice_number", "notice_type", "delivery_method", "recipient", "issued_at",
                   "delivered_at", "delivery_evidence", "document_record_id"], contract_number=c.contract_number)


@router.post("/contracts/{contract_id}/notices", status_code=201, tags=["Maturity and Overdue"])
def notice(contract_id: uuid.UUID, body: NoticeIn, actor: Actor = Depends(require("notice.issue")), db: Session = Depends(get_db, scope="function")):
    n = col_svc.issue_notice(db, actor, contract_id, body.notice_type, body.delivery_method, body.recipient, body.delivered,
                             body.delivery_evidence, body.language)
    return _notice(db, n)


@router.get("/notices", tags=["Maturity and Overdue"])
def notices(contract_id: uuid.UUID | None = None, params: PageParams = Depends(),
            actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    stmt = select(CustomerNotice).join(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids))
    if contract_id:
        stmt = stmt.where(CustomerNotice.contract_id == contract_id)
    return paginate(db, stmt, params, lambda n: _notice(db, n), None, CustomerNotice.issued_at.desc())


class DeliveryIn(Strict):
    evidence: str = Field(min_length=3, max_length=1000)


@router.post("/notices/{notice_id}/delivery", tags=["Maturity and Overdue"])
def notice_delivery(notice_id: uuid.UUID, body: DeliveryIn, actor: Actor = Depends(require("notice.issue")),
                    db: Session = Depends(get_db, scope="function")):
    return _notice(db, col_svc.record_delivery(db, actor, notice_id, body.evidence))


class ArrangementIn(Strict):
    until: date
    terms: str = Field(min_length=3, max_length=2000)


@router.post("/contracts/{contract_id}/arrangements", status_code=201, tags=["Maturity and Overdue"])
def arrangement(contract_id: uuid.UUID, body: ArrangementIn, actor: Actor = Depends(require("collections.arrangement")),
                db: Session = Depends(get_db, scope="function")):
    req = col_svc.request_arrangement(db, actor, contract_id, body.until, body.terms)
    return {"approval_request_id": str(req.id)}


class EvaluationIn(Strict):
    business_date: date | None = None


@router.post("/jobs/daily-evaluation", status_code=202, tags=["Maturity and Overdue"])
def run_evaluation(body: EvaluationIn, actor: Actor = Depends(require("system.jobs.run")), db: Session = Depends(get_db, scope="function")):
    return col_svc.daily_evaluation(db, actor, actor.branch_id, body.business_date or actor.business_date, "MANUAL")


@router.get("/jobs/daily-evaluation", tags=["Maturity and Overdue"])
def evaluations(actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    rows = db.execute(select(DailyEvaluation).where(DailyEvaluation.branch_id == actor.branch_id)
                      .order_by(DailyEvaluation.business_date.desc()).limit(30)).scalars()
    return [row(r, ["business_date", "counts", "integrity", "triggered_by", "created_at"]) for r in rows]


# ------------------------------------------------------------------------------------------------ forfeiture and disposal


@router.get("/forfeiture/eligible", tags=["Forfeiture and Disposal"])
def eligible(actor: Actor = Depends(require("forfeiture.view")), db: Session = Depends(get_db, scope="function")):
    from app.services import settings as settings_svc
    return {"policy": settings_svc.get(db, "forfeiture.policy"), "contracts": col_svc.eligible_contracts(db, actor)}


class ReviewIn(Strict):
    legal_check_reference: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=2000)


def _review(db, r: ForfeitureReview) -> dict:
    c = db.get(PawnContract, r.contract_id)
    return row(r, ["id", "contract_id", "status", "legal_check_reference", "notes", "outstanding_at_forfeiture",
                   "eligibility_snapshot", "approval_request_id", "created_at", "decided_at"],
               contract_number=c.contract_number, contract_status=c.status)


@router.post("/contracts/{contract_id}/forfeiture-reviews", status_code=201, tags=["Forfeiture and Disposal"])
def open_review(contract_id: uuid.UUID, body: ReviewIn, actor: Actor = Depends(require("forfeiture.request")),
                db: Session = Depends(get_db, scope="function")):
    return _review(db, forf_svc.open_review(db, actor, contract_id, body.legal_check_reference, body.notes))


@router.get("/forfeiture/reviews", tags=["Forfeiture and Disposal"])
def reviews(status: str | None = None, params: PageParams = Depends(), actor: Actor = Depends(require("forfeiture.view")),
            db: Session = Depends(get_db, scope="function")):
    stmt = select(ForfeitureReview).join(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids))
    if status:
        stmt = stmt.where(ForfeitureReview.status == status)
    return paginate(db, stmt, params, lambda r: _review(db, r), None, ForfeitureReview.created_at.desc())


@router.get("/forfeiture/items", tags=["Forfeiture and Disposal"])
def forfeited_items(params: PageParams = Depends(), actor: Actor = Depends(require("forfeiture.view")),
                    db: Session = Depends(get_db, scope="function")):
    stmt = select(PawnItem).where(PawnItem.branch_id.in_(actor.branch_ids),
                                  PawnItem.status.in_(("FORFEITED", "DISPOSAL_APPROVED")))

    def ser(it):
        out = items_svc.serialize(db, actor, it)
        da = db.execute(select(DisposalApproval).where(DisposalApproval.item_id == it.id)
                        .order_by(DisposalApproval.created_at.desc())).scalars().first()
        out["disposal_approval"] = row(da, ["id", "method", "minimum_price", "status", "approval_request_id"]) if da else None
        return out
    return paginate(db, stmt, params, ser, None, PawnItem.created_at)


class DisposalRequestIn(Strict):
    method: str
    minimum_price: DecimalStr
    valuation_basis: str = Field(min_length=3, max_length=1000)
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/items/{item_id}/disposal-requests", status_code=201, tags=["Forfeiture and Disposal"])
def disposal_request(item_id: uuid.UUID, body: DisposalRequestIn, actor: Actor = Depends(require("disposal.request")),
                     db: Session = Depends(get_db, scope="function")):
    da = forf_svc.request_disposal(db, actor, item_id, body.method, body.minimum_price, body.valuation_basis, body.reason)
    return row(da, ["id", "method", "minimum_price", "status", "approval_request_id"])


class DisposalIn(Strict):
    disposed_at: date | None = None
    sale_price: DecimalStr
    costs: DecimalStr = ZERO
    buyer: dict | None = None
    proceeds_method: str
    cashier_session_id: uuid.UUID | None = None
    reference: str | None = None
    handover_by: uuid.UUID | None = None


@router.post("/items/{item_id}/disposals", status_code=201, tags=["Forfeiture and Disposal"])
def record_disposal(item_id: uuid.UUID, body: DisposalIn, request: Request, key: str = Depends(idempotency_key),
                    actor: Actor = Depends(require("disposal.record")), db: Session = Depends(get_db, scope="function")):
    replay = idem.begin(db, actor, key, request.url.path, body.model_dump())
    if replay:
        return replay
    return idem.finish(db, actor, key, 201, forf_svc.record_disposal(db, actor, item_id, body.model_dump()))


@router.get("/disposals", tags=["Forfeiture and Disposal"])
def disposals(params: PageParams = Depends(), actor: Actor = Depends(require("forfeiture.view")), db: Session = Depends(get_db, scope="function")):
    stmt = (select(ItemDisposal, DisposalProceeds, PawnItem).join(DisposalProceeds, DisposalProceeds.item_disposal_id == ItemDisposal.id)
            .join(PawnItem, PawnItem.id == ItemDisposal.item_id).where(PawnItem.branch_id.in_(actor.branch_ids)))

    def ser(r):
        d, p, it = r
        return {"disposal_number": d.disposal_number, "item_number": it.item_number, "item_id": str(it.id),
                "method": d.method, "disposed_at": d.disposed_at.isoformat(), "sale_price": str(d.sale_price),
                "costs": str(d.costs), "proceeds": str(p.amount), "currency": p.currency,
                "outstanding_apportioned": str(p.outstanding_apportioned), "surplus_deficit": str(p.surplus_deficit),
                "surplus_handling": p.surplus_handling, "receipt_number": p.receipt_number}
    return paginate(db, stmt, params, ser, None, ItemDisposal.created_at.desc())


# ------------------------------------------------------------------------------------------------ cashier


class DrawerIn(Strict):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=100)
    currency: str = Field(min_length=3, max_length=3)
    is_active: bool = True


@router.get("/cash-drawers", tags=["Cashier"])
def drawers(actor: Actor = Depends(require("cash.session.open", "cash.view", "settings.manage", any_of=True)),
            db: Session = Depends(get_db, scope="function")):
    out = []
    for d in db.execute(select(CashDrawer).where(CashDrawer.branch_id.in_(actor.branch_ids)).order_by(CashDrawer.code)).scalars():
        s = db.execute(select(CashierSession).where(CashierSession.drawer_id == d.id,
                                                    CashierSession.status.in_(("OPEN", "REOPENED", "PENDING_APPROVAL")))).scalar_one_or_none()
        out.append(row(d, ["id", "code", "name", "currency", "is_active"],
                       session={"id": str(s.id), "status": s.status, "cashier_id": str(s.cashier_id)} if s else None))
    return out


@router.post("/cash-drawers", status_code=201, tags=["Cashier"])
def create_drawer(body: DrawerIn, actor: Actor = Depends(require("settings.manage", "policy.manage", any_of=True)),
                  db: Session = Depends(get_db, scope="function")):
    d = cash_svc.save_drawer(db, actor, body.code, body.name, body.currency, body.is_active)
    return row(d, ["id", "code", "name", "currency", "is_active"])


@router.put("/cash-drawers/{drawer_id}", tags=["Cashier"])
def update_drawer(drawer_id: uuid.UUID, body: DrawerIn, actor: Actor = Depends(require("settings.manage", "policy.manage", any_of=True)),
                  db: Session = Depends(get_db, scope="function")):
    d = cash_svc.save_drawer(db, actor, body.code, body.name, body.currency, body.is_active, drawer_id)
    return row(d, ["id", "code", "name", "currency", "is_active"])


class OpenSessionIn(Strict):
    drawer_id: uuid.UUID
    opening_amount: DecimalStr
    opening_source: str
    denominations: dict[str, int] | None = None
    note: str | None = Field(None, max_length=1000)


class ConfirmOpeningIn(Strict):
    counted_amount: DecimalStr


def _session(db: Session, actor: Actor, s: CashierSession, detail: bool = False) -> dict:
    from app.services import settings as settings_svc
    cashier = db.get(User, s.cashier_id)
    drawer = db.get(CashDrawer, s.drawer_id)
    blind = bool(settings_svc.get(db, "cash.blind_count", False)) and s.status in cash_svc.OPEN_STATES and s.cashier_id == actor.user_id
    out = row(s, ["id", "session_number", "currency", "business_date", "opening_amount", "opening_source", "status",
                  "opened_at", "closed_at", "reopen_count", "opening_denominations", "opening_expected_amount",
                  "opening_confirmed_at", "opening_approval_request_id", "opening_note"],
              cashier={"id": str(cashier.id), "name": cashier.display_name}, drawer={"id": str(drawer.id), "code": drawer.code,
                                                                                    "name": drawer.name},
              is_mine=s.cashier_id == actor.user_id, blind_count=blind,
              opening_confirmed_by=(lambda u: {"id": str(u.id), "name": u.display_name} if u else None)(
                  db.get(User, s.opening_confirmed_by) if s.opening_confirmed_by else None))
    summ = cash_svc.summary(db, s)
    if blind:
        summ = {k: v for k, v in summ.items() if k not in ("expected",)}
    out["summary"] = summ
    if detail:
        out["movements"] = [row(m, ["id", "direction", "purpose", "amount", "source_type", "contract_id", "reference",
                                    "occurred_at", "business_date"])
                            for m in db.execute(select(CashMovement).where(CashMovement.session_id == s.id)
                                                .order_by(CashMovement.id.desc())).scalars()]
        out["reconciliations"] = [row(r, ["id", "sequence", "expected_amount", "counted_amount", "difference", "tolerance",
                                          "status", "explanation", "approval_request_id", "reconciled_at", "denominations"])
                                  for r in db.execute(select(CashReconciliation).where(CashReconciliation.session_id == s.id)
                                                      .order_by(CashReconciliation.sequence)).scalars()]
        if blind:
            for r in out["reconciliations"]:
                r.pop("expected_amount", None)
    return out


@router.get("/cashier-sessions/current", tags=["Cashier"])
def current_session(actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    s = db.execute(select(CashierSession).where(CashierSession.cashier_id == actor.user_id,
                                                CashierSession.status.in_(cash_svc.LIVE_STATES))).scalar_one_or_none()
    return _session(db, actor, s, detail=True) if s else None


@router.post("/cashier-sessions", status_code=201, tags=["Cashier"])
def open_session(body: OpenSessionIn, actor: Actor = Depends(require("cash.session.open")), db: Session = Depends(get_db, scope="function")):
    s = cash_svc.open_session(db, actor, body.drawer_id, body.opening_amount, body.opening_source, body.denominations,
                              body.note)
    return _session(db, actor, s, True)


@router.post("/cashier-sessions/{session_id}/confirm-opening", tags=["Cashier"])
def confirm_opening(session_id: uuid.UUID, body: ConfirmOpeningIn, actor: Actor = Depends(require("cash.transfer.confirm")),
                    db: Session = Depends(get_db, scope="function")):
    """FR-CSH-001: a second user counts and confirms the opening float."""
    return _session(db, actor, cash_svc.confirm_opening(db, actor, session_id, body.counted_amount), True)


@router.post("/cashier-sessions/{session_id}/cancel-opening", tags=["Cashier"])
def cancel_opening(session_id: uuid.UUID, body: ReasonIn, actor: Actor = Depends(require("cash.session.open")),
                   db: Session = Depends(get_db, scope="function")):
    return _session(db, actor, cash_svc.cancel_opening(db, actor, session_id, body.reason), True)


@router.get("/cashier-sessions", tags=["Cashier"])
def list_sessions(business_date: date | None = None, cashier_id: uuid.UUID | None = None, status: str | None = None,
                  params: PageParams = Depends(), actor: Actor = Depends(require("cash.view", "cash.session.view", any_of=True)),
                  db: Session = Depends(get_db, scope="function")):
    stmt = select(CashierSession).where(CashierSession.branch_id.in_(actor.branch_ids))
    if not actor.can("cash.view"):
        stmt = stmt.where(CashierSession.cashier_id == actor.user_id)
    if business_date:
        stmt = stmt.where(CashierSession.business_date == business_date)
    if cashier_id:
        stmt = stmt.where(CashierSession.cashier_id == cashier_id)
    if status:
        stmt = stmt.where(CashierSession.status == status)
    return paginate(db, stmt, params, lambda s: _session(db, actor, s), None, CashierSession.opened_at.desc())


@router.get("/cashier-sessions/{session_id}", tags=["Cashier"])
def get_session(session_id: uuid.UUID, actor: Actor = Depends(require("cash.view", "cash.session.view", any_of=True)),
                db: Session = Depends(get_db, scope="function")):
    s = db.get(CashierSession, session_id)
    if s is None or s.branch_id not in actor.branch_ids or (not actor.can("cash.view") and s.cashier_id != actor.user_id):
        raise not_found("Cashier session")
    return _session(db, actor, s, True)


class CloseIn(Strict):
    counted_amount: DecimalStr
    denominations: dict[str, int] | None = None
    explanation: str | None = Field(default=None, max_length=1000)


@router.post("/cashier-sessions/{session_id}/close", tags=["Cashier"])
def close_session(session_id: uuid.UUID, body: CloseIn, request: Request, key: str = Depends(idempotency_key),
                  actor: Actor = Depends(require("cash.session.close")), db: Session = Depends(get_db, scope="function")):
    replay = idem.begin(db, actor, key, request.url.path, body.model_dump())
    if replay:
        return replay
    s = cash_svc.close_session(db, actor, session_id, body.counted_amount, body.denominations, body.explanation)
    return idem.finish(db, actor, key, 200, _session(db, actor, s, True))


@router.post("/cashier-sessions/{session_id}/reopen", status_code=201, tags=["Cashier"])
def reopen(session_id: uuid.UUID, body: ReasonIn, actor: Actor = Depends(require("cash.session.reopen.request")),
           db: Session = Depends(get_db, scope="function")):
    req = cash_svc.request_reopen(db, actor, session_id, body.reason)
    return {"approval_request_id": str(req.id)}


class TransferIn(Strict):
    from_type: str = Field(pattern="^(SESSION|VAULT|BANK)$")
    to_type: str = Field(pattern="^(SESSION|VAULT|BANK)$")
    amount: DecimalStr
    currency: str = Field(min_length=3, max_length=3)
    from_session_id: uuid.UUID | None = None
    to_session_id: uuid.UUID | None = None
    reference: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=1000)


def _transfer(db, t: CashTransfer) -> dict:
    names = dict(db.execute(select(User.id, User.display_name)).all())
    sess = {s.id: s.session_number for s in db.execute(select(CashierSession).where(
        CashierSession.id.in_([x for x in (t.from_session_id, t.to_session_id) if x] or [uuid.uuid4()]))).scalars()}
    return row(t, ["id", "transfer_number", "from_type", "to_type", "amount", "currency", "reference", "notes", "status",
                   "created_at", "confirmed_at", "approval_request_id", "from_session_id", "to_session_id", "sent_by"],
               sent_by_name=names.get(t.sent_by), received_by_name=names.get(t.received_by),
               from_session=sess.get(t.from_session_id), to_session=sess.get(t.to_session_id))


@router.post("/cash-transfers", status_code=201, tags=["Cashier"])
def transfer(body: TransferIn, request: Request, key: str = Depends(idempotency_key),
             actor: Actor = Depends(require("cash.transfer.request")), db: Session = Depends(get_db, scope="function")):
    replay = idem.begin(db, actor, key, request.url.path, body.model_dump())
    if replay:
        return replay
    t = cash_svc.request_transfer(db, actor, body.from_type, body.to_type, body.amount, body.currency, body.from_session_id,
                                  body.to_session_id, body.reference, body.notes)
    return idem.finish(db, actor, key, 201, _transfer(db, t))


@router.get("/cash-transfers", tags=["Cashier"])
def transfers(status: str | None = None, params: PageParams = Depends(),
              actor: Actor = Depends(require("cash.view", "cash.transfer.request", "cash.transfer.confirm", any_of=True)),
              db: Session = Depends(get_db, scope="function")):
    stmt = select(CashTransfer).where(CashTransfer.branch_id.in_(actor.branch_ids))
    if status:
        stmt = stmt.where(CashTransfer.status.in_(status.split(",")))
    return paginate(db, stmt, params, lambda t: _transfer(db, t), None, CashTransfer.created_at.desc())


@router.post("/cash-transfers/{transfer_id}/confirm", tags=["Cashier"])
def confirm_transfer(transfer_id: uuid.UUID, request: Request, key: str = Depends(idempotency_key),
                     actor: Actor = Depends(require("cash.transfer.confirm")), db: Session = Depends(get_db, scope="function")):
    replay = idem.begin(db, actor, key, request.url.path, {"transfer_id": str(transfer_id)})
    if replay:
        return replay
    return idem.finish(db, actor, key, 200, _transfer(db, cash_svc.confirm_transfer(db, actor, transfer_id)))


@router.post("/cash-transfers/{transfer_id}/cancel", tags=["Cashier"])
def cancel_transfer(transfer_id: uuid.UUID, body: ReasonIn,
                    actor: Actor = Depends(require("cash.transfer.request", "cash.transfer.approve", any_of=True)),
                    db: Session = Depends(get_db, scope="function")):
    return _transfer(db, cash_svc.cancel_transfer(db, actor, transfer_id, body.reason))


@router.get("/reconciliations/daily", tags=["Cashier"])
def daily_reconciliation(business_date: date | None = None, actor: Actor = Depends(require("cash.view")),
                         db: Session = Depends(get_db, scope="function")):
    from app.reports import catalogue
    return catalogue.run(db, actor, "RPT-12", {"business_date": (business_date or actor.business_date).isoformat()})


# ------------------------------------------------------------------------------------------------ documents


def _doc(db, d: DocumentRecord) -> dict:
    c = db.get(PawnContract, d.contract_id) if d.contract_id else None
    u = db.get(User, d.generated_by)
    return row(d, ["id", "document_number", "doc_type", "contract_id", "entity_type", "entity_id", "template_version",
                   "language", "sha256", "generated_at", "is_reprint", "original_id"],
               contract_number=c.contract_number if c else None, generated_by=u.display_name if u else None)


@router.get("/documents", tags=["Documents"])
def documents(contract_id: uuid.UUID | None = None, entity_id: uuid.UUID | None = None, doc_type: str | None = None,
              params: PageParams = Depends(), actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    stmt = select(DocumentRecord).where(DocumentRecord.branch_id.in_(actor.branch_ids))
    if contract_id:
        stmt = stmt.where(DocumentRecord.contract_id == contract_id)
    if entity_id:
        stmt = stmt.where(DocumentRecord.entity_id == entity_id)
    if doc_type:
        stmt = stmt.where(DocumentRecord.doc_type == doc_type)
    return paginate(db, stmt, params, lambda d: _doc(db, d), None, DocumentRecord.generated_at.desc())


@router.get("/documents/{doc_id}/pdf", tags=["Documents"])
def document_pdf(doc_id: uuid.UUID, actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    from app.documents import service as doc_svc
    d = db.get(DocumentRecord, doc_id)
    if d is None or d.branch_id not in actor.branch_ids:
        raise not_found("Document")
    audit(db, actor, "document.view", entity_type="document", entity_id=d.id, contract_id=d.contract_id)
    return Response(doc_svc.pdf_bytes(db, d), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{d.document_number}.pdf"', "Cache-Control": "no-store"})


class DocumentSendIn(Strict):
    channel: str = Field(default="EMAIL", pattern="^EMAIL$")


@router.post("/documents/{doc_id}/send", status_code=202, tags=["Documents"])
def send_document(doc_id: uuid.UUID, body: DocumentSendIn, actor: Actor = Depends(require("document.send")),
                  db: Session = Depends(get_db, scope="function")):
    """FR-DOC-009: email the PDF to the customer's email address, only if they consented to email on that contact."""
    from app.core.audit import audit
    from app.models.contracts import PawnContract
    from app.models.customers import Customer
    from app.services import messaging
    d = db.get(DocumentRecord, doc_id)
    if d is None or d.branch_id not in actor.branch_ids:
        raise ApiError(404, "NOT_FOUND", "Document not found")
    if not messaging.enabled("EMAIL"):
        raise ApiError(422, "BUSINESS_RULE_VIOLATION", "Email is not configured on this system", rule_id="FR-DOC-009")
    c = db.get(PawnContract, d.contract_id) if d.contract_id else None
    cust = db.get(Customer, c.customer_id) if c else None
    contact = messaging.customer_contact(db, cust.id, "EMAIL") if cust else None
    if contact is None:
        raise ApiError(422, "BUSINESS_RULE_VIOLATION", "The customer has no email address with consent to email",
                       rule_id="FR-DOC-009")
    km = cust.preferred_language == "km"
    subject = (f"ឯកសារ {d.document_number}" if km else f"Your document {d.document_number}")
    text_body = ("សូមមើលឯកសារភ្ជាប់ពីហាងបញ្ចាំ។ សូមរក្សាវាទុក។" if km else
                 "Please find attached your document from the pawn shop. Keep it for your records.")
    m = messaging.queue(db, channel="EMAIL", purpose="DOCUMENT", recipient=contact.value, subject=subject, body=text_body,
                        language=cust.preferred_language, branch_id=d.branch_id, customer_id=cust.id,
                        contract_id=d.contract_id, document_id=d.id, attachment_file_id=d.file_id, queued_by=actor.user_id)
    audit(db, actor, "document.send", entity_type="document", entity_id=d.id, after={"channel": "EMAIL", "message_id": str(m.id)})
    return messaging.row(m)


@router.get("/messages", tags=["Documents"])
def messages(status: str | None = None, channel: str | None = None, purpose: str | None = None,
             customer_id: uuid.UUID | None = None, contract_id: uuid.UUID | None = None, params: PageParams = Depends(),
             actor: Actor = Depends(require("message.view")), db: Session = Depends(get_db, scope="function")):
    """Outgoing email/SMS log (FR-MAT-003 "reminders queued and logged")."""
    from app.models.system import OutboundMessage
    from app.services import messaging
    stmt = select(OutboundMessage).where(OutboundMessage.branch_id.in_(actor.branch_ids))
    for col, v in ((OutboundMessage.status, status), (OutboundMessage.channel, channel), (OutboundMessage.purpose, purpose),
                   (OutboundMessage.customer_id, customer_id), (OutboundMessage.contract_id, contract_id)):
        if v:
            stmt = stmt.where(col == v)
    out = paginate(db, stmt, params, messaging.row, None, OutboundMessage.created_at.desc())
    out["channels"] = {ch: messaging.enabled(ch) for ch in messaging.CHANNELS}
    return out


@router.post("/messages/{message_id}/retry", tags=["Documents"])
def retry_message(message_id: uuid.UUID, actor: Actor = Depends(require("message.view", "system.jobs.run")),
                  db: Session = Depends(get_db, scope="function")):
    from app.core.audit import audit
    from app.models.system import OutboundMessage
    from app.services import messaging
    m = db.get(OutboundMessage, message_id)
    if m is None or m.branch_id not in actor.branch_ids:
        raise ApiError(404, "NOT_FOUND", "Message not found")
    if m.status != "FAILED" or m.purpose in messaging.SECRET_PURPOSES:
        raise ApiError(409, "INVALID_STATE", "Only failed messages can be sent again (reset links are never resent)")
    from datetime import datetime, timezone
    m.status, m.attempts, m.run_after = "QUEUED", 0, datetime.now(timezone.utc)
    audit(db, actor, "message.retry", entity_type="message", entity_id=m.id)
    return messaging.row(m)


@router.post("/documents/{doc_id}/reprint", status_code=201, tags=["Documents"])
def reprint(doc_id: uuid.UUID, actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    from app.documents import service as doc_svc
    return _doc(db, doc_svc.reprint(db, actor, doc_id))


@router.post("/contracts/{contract_id}/statement", status_code=201, tags=["Documents"])
def statement(contract_id: uuid.UUID, actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    from app.documents import service as doc_svc
    return _doc(db, doc_svc.statement_doc(db, actor, contract_id))


@router.post("/contracts/{contract_id}/documents/regenerate", status_code=202, tags=["Documents"])
def regenerate(contract_id: uuid.UUID, actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    """Re-queue issue of activation documents if the original job failed (never duplicates existing documents)."""
    from app.services import jobs
    c = contracts_svc.get(db, actor, contract_id)
    if not db.execute(select(DocumentRecord.id).where(DocumentRecord.contract_id == c.id, DocumentRecord.doc_type == "CONTRACT")).first():
        from app.models.system import Job
        for j in db.execute(select(Job).where(Job.dedupe_key == f"docs:activation:{c.id}")).scalars():
            j.status, j.error = "PENDING", None
        jobs.enqueue(db, "documents.contract", {"contract_id": str(c.id), "user_id": str(actor.user_id)}, f"docs:activation:{c.id}")
    return {"queued": True}


class TemplateIn(Strict):
    doc_type: str
    language: str = Field(default="en", pattern="^(en|km)$")
    title: str = Field(min_length=2, max_length=200)
    legal_text: str = Field(default="", max_length=20000)
    footer_text: str = Field(default="", max_length=2000)


TEMPLATE_FIELDS = ["id", "doc_type", "language", "version", "title", "legal_text", "footer_text", "status", "activated_at",
                   "created_at", "created_by"]


def _tpl(t: DocumentTemplate, actor: Actor) -> dict:
    from app.documents import placeholders
    return row(t, TEMPLATE_FIELDS, has_logo=t.logo_file_id is not None, is_mine=t.created_by == actor.user_id,
               placeholders_used=sorted(placeholders.used(t.legal_text) | placeholders.used(t.footer_text)))


@router.get("/document-templates", tags=["Documents"])
def templates(actor: Actor = Depends(require("settings.view", "template.manage", any_of=True)), db: Session = Depends(get_db, scope="function")):
    return [_tpl(t, actor)
            for t in db.execute(select(DocumentTemplate).order_by(DocumentTemplate.doc_type, DocumentTemplate.version.desc())).scalars()]


@router.get("/document-templates/placeholders", tags=["Documents"])
def template_placeholders(actor: Actor = Depends(require("settings.view", "template.manage", any_of=True))):
    from app.documents import placeholders
    return [{"name": k, "token": "{{" + k + "}}", "description": v} for k, v in placeholders.PLACEHOLDERS.items()]


@router.get("/document-templates/{template_id}/preview", tags=["Documents"])
def preview_template(template_id: uuid.UUID, format: str = Query("html", pattern="^(html|pdf)$"),
                     actor: Actor = Depends(require("settings.view", "template.manage", any_of=True)),
                     db: Session = Depends(get_db, scope="function")):
    """FR-DOC-001: specimen rendering of any version (draft or active). Not numbered, stored or registered."""
    from app.documents import service as doc_svc
    from app.documents.render import PdfEngineUnavailable, render_pdf
    t = db.get(DocumentTemplate, template_id)
    if t is None:
        raise not_found("Template")
    html = doc_svc.preview(db, actor, t)
    if format == "html":
        return Response(html, media_type="text/html; charset=utf-8")   # global CSP: default-src 'none'; shown in a sandboxed frame
    try:
        pdf = render_pdf(html)
    except PdfEngineUnavailable as exc:
        raise ApiError(503, "PDF_ENGINE_UNAVAILABLE", str(exc))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{t.doc_type.lower()}-v{t.version}-specimen.pdf"'})


@router.post("/document-templates/{template_id}/logo", tags=["Documents"])
async def template_logo(template_id: uuid.UUID, file: UploadFile = File(...), actor: Actor = Depends(require("template.manage")),
                        db: Session = Depends(get_db, scope="function")):
    """Logo of a draft version, set by its author so that activation by another user still reviews every change."""
    from app.services import files as files_svc
    t = db.get(DocumentTemplate, template_id)
    if t is None:
        raise not_found("Template")
    if t.status != "DRAFT":
        raise ApiError(409, "INVALID_STATE", "Only a draft template version can change; create a new version")
    if t.created_by != actor.user_id:
        raise ApiError(403, "PERMISSION_DENIED", "Only the author of the draft can change it")
    data = await file.read()
    if len(data) > 512 * 1024:
        raise ApiError(413, "VALIDATION_ERROR", "Logo must be 512 KB or smaller")
    f = files_svc.store_upload(db, actor, data, file.filename, ("image/png", "image/jpeg"))
    t.logo_file_id = f.id
    audit(db, actor, "template.logo", entity_type="document_template", entity_id=t.id,
          after={"file": str(f.id), "sha256": f.sha256, "bytes": f.size_bytes})
    return _tpl(t, actor)


@router.post("/document-templates", status_code=201, tags=["Documents"])
def create_template(body: TemplateIn, actor: Actor = Depends(require("template.manage")), db: Session = Depends(get_db, scope="function")):
    from app.seed import TEMPLATES
    from app.documents import placeholders
    if body.doc_type not in TEMPLATES:
        raise ApiError(422, "VALIDATION_ERROR", "Unknown document type")
    placeholders.validate("legal_text", body.legal_text)
    placeholders.validate("footer_text", body.footer_text)
    v = (db.execute(select(func.max(DocumentTemplate.version)).where(DocumentTemplate.doc_type == body.doc_type,
                                                                     DocumentTemplate.language == body.language)).scalar() or 0) + 1
    t = DocumentTemplate(doc_type=body.doc_type, language=body.language, version=v, title=body.title,
                         legal_text=body.legal_text, footer_text=body.footer_text, status="DRAFT", created_by=actor.user_id)
    db.add(t)
    db.flush()
    audit(db, actor, "template.create", entity_type="document_template", entity_id=t.id,
          after={"doc_type": t.doc_type, "version": v, "language": t.language})
    return _tpl(t, actor)


@router.post("/document-templates/{template_id}/activate", tags=["Documents"])
def activate_template(template_id: uuid.UUID, actor: Actor = Depends(require("template.manage")), db: Session = Depends(get_db, scope="function")):
    t = db.get(DocumentTemplate, template_id)
    if t is None:
        raise not_found("Template")
    if t.status != "DRAFT":
        raise ApiError(409, "INVALID_STATE", "Only draft templates can be activated")
    if t.created_by == actor.user_id:
        raise ApiError(403, "SELF_APPROVAL_NOT_ALLOWED", "Another user must activate the template", rule_id="BR-AUT-002")
    for old in db.execute(select(DocumentTemplate).where(DocumentTemplate.doc_type == t.doc_type,
                                                         DocumentTemplate.language == t.language,
                                                         DocumentTemplate.status == "ACTIVE")).scalars():
        old.status = "RETIRED"
    db.flush()
    t.status, t.activated_by, t.activated_at = "ACTIVE", actor.user_id, datetime.now(timezone.utc)
    audit(db, actor, "template.activate", entity_type="document_template", entity_id=t.id, after={"version": t.version})
    return row(t, ["id", "doc_type", "language", "version", "status"])


# ------------------------------------------------------------------------------------------------ expenses (FR-CSH-006)


class ExpenseIn(Strict):
    category_code: str = Field(min_length=1, max_length=30)
    amount: DecimalStr
    currency: str = Field(min_length=3, max_length=3)
    receipt_reference: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=3, max_length=1000)
    payee: str | None = Field(default=None, max_length=200)
    cashier_session_id: uuid.UUID | None = None


def _expense(db: Session, e) -> dict:
    from app.services import expenses as exp_svc
    names = {c["code"]: c["name"] for c in exp_svc.categories(db)}
    u = db.get(User, e.recorded_by)
    s = db.get(CashierSession, e.session_id)
    return row(e, ["id", "expense_number", "category_code", "description", "payee", "amount", "currency", "receipt_reference",
                   "business_date", "status", "approval_request_id", "created_at", "posted_at", "recorded_by"],
               category_name=names.get(e.category_code, e.category_code), recorded_by_name=u.display_name if u else None,
               session_number=s.session_number if s else None)


@router.get("/expense-categories", tags=["Cashier"])
def expense_categories(actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    from app.services import expenses as exp_svc
    return exp_svc.categories(db)


@router.post("/expenses", status_code=201, tags=["Cashier"])
def record_expense(body: ExpenseIn, request: Request, key: str = Depends(idempotency_key),
                   actor: Actor = Depends(require("expense.record")), db: Session = Depends(get_db, scope="function")):
    from app.services import expenses as exp_svc
    replay = idem.begin(db, actor, key, request.url.path, body.model_dump())
    if replay:
        return replay
    e = exp_svc.record(db, actor, body.cashier_session_id, body.category_code, body.amount, body.currency,
                       body.receipt_reference, body.description, body.payee)
    return idem.finish(db, actor, key, 201, _expense(db, e))


@router.get("/expenses", tags=["Cashier"])
def list_expenses(date_from: date | None = None, date_to: date | None = None, status: str | None = None,
                  mine: bool = False, params: PageParams = Depends(), actor: Actor = Depends(authenticated),
                  db: Session = Depends(get_db, scope="function")):
    """Own expenses for cashiers; all branch expenses for cash.view or expense.approve holders."""
    from app.models.cash import OperatingExpense
    stmt = select(OperatingExpense).where(OperatingExpense.branch_id.in_(actor.branch_ids))
    if mine or not (actor.can("cash.view") or actor.can("expense.approve")):
        stmt = stmt.where(OperatingExpense.recorded_by == actor.user_id)
    if date_from:
        stmt = stmt.where(OperatingExpense.business_date >= date_from)
    if date_to:
        stmt = stmt.where(OperatingExpense.business_date <= date_to)
    if status:
        stmt = stmt.where(OperatingExpense.status == status)
    return paginate(db, stmt, params, lambda e: _expense(db, e),
                    {"business_date": OperatingExpense.business_date, "amount": OperatingExpense.amount},
                    OperatingExpense.created_at.desc())


@router.post("/expenses/{expense_id}/cancel", tags=["Cashier"])
def cancel_expense(expense_id: uuid.UUID, body: ReasonIn, actor: Actor = Depends(require("expense.record")),
                   db: Session = Depends(get_db, scope="function")):
    from app.services import expenses as exp_svc
    return _expense(db, exp_svc.cancel(db, actor, expense_id, body.reason))


# ------------------------------------------------------------------------------------------------ holidays


class HolidayIn(Strict):
    date: date
    name: str = Field(min_length=2, max_length=200)


@router.get("/holidays", tags=["Settings"])
def holidays(actor: Actor = Depends(require("settings.view")), db: Session = Depends(get_db, scope="function")):
    return [row(h, ["id", "date", "name"]) for h in db.execute(select(Holiday).where(Holiday.branch_id == actor.branch_id)
                                                                .order_by(Holiday.date)).scalars()]


@router.post("/holidays", status_code=201, tags=["Settings"])
def add_holiday(body: HolidayIn, actor: Actor = Depends(require("policy.manage")), db: Session = Depends(get_db, scope="function")):
    if db.execute(select(Holiday.id).where(Holiday.branch_id == actor.branch_id, Holiday.date == body.date)).first():
        raise ApiError(409, "CONFLICT", "Holiday already recorded for this date")
    h = Holiday(branch_id=actor.branch_id, date=body.date, name=body.name)
    db.add(h)
    db.flush()
    audit(db, actor, "holiday.add", entity_type="holiday", entity_id=h.id, after={"date": body.date, "name": body.name})
    return row(h, ["id", "date", "name"])


@router.post("/holidays/{holiday_id}/remove", tags=["Settings"])
def remove_holiday(holiday_id: uuid.UUID, body: ReasonIn, actor: Actor = Depends(require("policy.manage")),
                   db: Session = Depends(get_db, scope="function")):
    """FR-CFG-004 AC1: holiday changes never alter stored maturity dates of existing contracts."""
    h = db.get(Holiday, holiday_id)
    if h is None or h.branch_id != actor.branch_id:
        raise not_found("Holiday")
    audit(db, actor, "holiday.remove", entity_type="holiday", entity_id=h.id, before={"date": h.date, "name": h.name},
          reason=body.reason)
    db.delete(h)
    return {"removed": True}


# ------------------------------------------------------------------------------------------------ search


@router.get("/search", tags=["Search"])
def search(q: str = Query(min_length=2, max_length=60), actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    """Global counter search: ticket, contract, customer number/name/phone, item number, serial (NFR-CMP-005)."""
    q = q.strip()
    results = []
    if actor.can("contract.view"):
        c = contracts_svc.find(db, actor, q)
        if c:
            results.append({"type": "contract", "id": str(c.id), "title": c.contract_number or c.draft_number,
                            "subtitle": f"{c.status} · ticket {c.ticket_number or '—'}", "href": f"/contracts/{c.id}"})
        for c in db.execute(select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids), or_(
                PawnContract.contract_number.ilike(f"%{q}%"), PawnContract.ticket_number.ilike(f"%{q}%"),
                PawnContract.draft_number.ilike(f"%{q}%"))).limit(5)).scalars():
            if not any(r["id"] == str(c.id) for r in results):
                results.append({"type": "contract", "id": str(c.id), "title": c.contract_number or c.draft_number,
                                "subtitle": f"{c.status} · ticket {c.ticket_number or '—'}", "href": f"/contracts/{c.id}"})
    if actor.can("customer.view"):
        for cu in db.execute(customers_svc.search(db, actor, q, None).limit(6)).scalars():
            results.append({"type": "customer", "id": str(cu.id), "title": cu.full_name_en,
                            "subtitle": f"{cu.customer_number} · {customers_svc.primary_phone(db, cu.id) or ''}",
                            "href": f"/customers/{cu.id}"})
    if actor.can("item.view"):
        for it in db.execute(items_svc.search(actor, q, None, None, None, None).limit(6)).scalars():
            results.append({"type": "item", "id": str(it.id), "title": f"{it.item_number} · {it.description[:40]}",
                            "subtitle": f"{it.status}{' · S/N ' + it.serial_number if it.serial_number else ''}",
                            "href": f"/items/{it.id}"})
    return {"query": q, "results": results[:20]}


# ------------------------------------------------------------------------------------------------ dashboard


@router.get("/dashboard", tags=["Dashboard"])
def dashboard(actor: Actor = Depends(require("dashboard.view")), db: Session = Depends(get_db, scope="function")):
    from app.reports import dashboard as dash
    return dash.build(db, actor)


@router.get("/work-queue", tags=["Dashboard"])
def work_queue(actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    from app.reports import dashboard as dash
    return dash.tasks(db, actor)
