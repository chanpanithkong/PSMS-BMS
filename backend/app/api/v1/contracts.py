"""/loan-products, /contracts, /calculations, /payments, /refunds, renewals, redemption and release
(SRS §9.2.5–9.2.9)."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.common import PageParams, Strict, paginate, row
from app.core import idempotency as idem
from app.core.context import Actor
from app.core.db import get_db
from app.core.deps import authenticated, idempotency_key, require
from app.core.errors import ApiError, not_found
from app.core.money import DecimalStr, ZERO
from app.models.config import LoanProduct
from app.models.contracts import ItemRelease, PawnContract, Payment, Refund
from app.services import amendments as amend_svc
from app.services import contracts as svc
from app.services import payments as pay_svc
from app.services import products as product_svc
from app.services import redemption as red_svc
from app.services import renewals as ren_svc

router = APIRouter()


# ------------------------------------------------------------------------------------------------ products


class FeeIn(Strict):
    fee_code: str = Field(min_length=1, max_length=30, pattern=r"^[A-Za-z0-9_]+$")
    name: str = Field(min_length=1, max_length=200)
    trigger: str
    calc_type: str
    value: DecimalStr = ZERO
    tiers: list[dict] = []
    min_amount: DecimalStr | None = None
    max_amount: DecimalStr | None = None
    deduct_from_disbursement: bool = False
    waivable: bool = False


class ProductIn(Strict):
    code: str | None = Field(default=None, max_length=30, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    currency: str = Field(min_length=3, max_length=3)
    interest_method: str
    rate: DecimalStr
    rate_unit: str
    day_count_basis: str | None = None
    period_type: str | None = None
    period_days: int | None = None
    min_charge_days: int = Field(ge=0)
    term_length: int = Field(gt=0)
    term_unit: str
    maturity_adjustment: str
    grace_days: int = Field(ge=0)
    interest_accrual_end: str
    flat_post_maturity: str | None = None
    overdue_rule: dict
    early_redemption_rule: str
    renewal_rule: dict
    allocation_order: list[str]
    rounding_mode: str
    cash_rounding_unit: DecimalStr | None = None
    min_principal: DecimalStr
    max_principal: DecimalStr
    max_ltv: DecimalStr
    partial_payment_allowed: bool
    min_partial_payment: DecimalStr | None = None
    charges_only_payment_allowed: bool
    overpayment_credit_allowed: bool
    legal_review_reference: str | None = Field(default=None, max_length=500)
    fees: list[FeeIn] = []


def _product(db: Session, p: LoanProduct) -> dict:
    fees = product_svc.fees_of(db, p)
    return {**row(p, ["id", "code", "version", "status", "is_illustrative", "approved_at", "effective_from",
                      "approval_request_id", "created_at"] + product_svc.PRODUCT_FIELDS),
            "fees": [row(f, ["id"] + product_svc.FEE_FIELDS) for f in fees]}


@router.get("/loan-products", tags=["Loan Products"])
def list_products(status: str | None = None, actor: Actor = Depends(require("policy.view", "contract.view", any_of=True)),
                  db: Session = Depends(get_db, scope="function")):
    q = select(LoanProduct).order_by(LoanProduct.code, LoanProduct.version.desc())
    if status:
        q = q.where(LoanProduct.status.in_(status.split(",")))
    elif not actor.can("policy.view"):
        q = q.where(LoanProduct.status == "ACTIVE")
    return [_product(db, p) for p in db.execute(q).scalars()]


@router.get("/loan-products/{product_id}", tags=["Loan Products"])
def get_product(product_id: uuid.UUID, actor: Actor = Depends(require("policy.view", "contract.view", any_of=True)),
                db: Session = Depends(get_db, scope="function")):
    return _product(db, product_svc.get(db, product_id))


@router.post("/loan-products", status_code=201, tags=["Loan Products"])
def create_product(body: ProductIn, actor: Actor = Depends(require("policy.manage")), db: Session = Depends(get_db, scope="function")):
    if not body.code:
        raise ApiError(422, "VALIDATION_ERROR", "Product code is required", errors=[{"field": "code", "message": "Required"}])
    data = body.model_dump(exclude={"fees"})
    return _product(db, product_svc.create(db, actor, data, [f.model_dump() for f in body.fees]))


@router.put("/loan-products/{product_id}", tags=["Loan Products"])
def update_product(product_id: uuid.UUID, body: ProductIn, actor: Actor = Depends(require("policy.manage")),
                   db: Session = Depends(get_db, scope="function")):
    data = body.model_dump(exclude={"fees", "code"})
    return _product(db, product_svc.update_draft(db, actor, product_id, data, [f.model_dump() for f in body.fees]))


class ReasonIn(Strict):
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/loan-products/{product_id}/submit", tags=["Loan Products"])
def submit_product(product_id: uuid.UUID, body: ReasonIn, actor: Actor = Depends(require("policy.manage")),
                   db: Session = Depends(get_db, scope="function")):
    p, req = product_svc.submit(db, actor, product_id, body.reason)
    return {**_product(db, p), "approval_request_id": str(req.id)}


@router.post("/loan-products/{product_id}/new-version", status_code=201, tags=["Loan Products"])
def new_version(product_id: uuid.UUID, actor: Actor = Depends(require("policy.manage")), db: Session = Depends(get_db, scope="function")):
    return _product(db, product_svc.new_version(db, actor, product_id))


@router.post("/loan-products/{product_id}/retire", tags=["Loan Products"])
def retire(product_id: uuid.UUID, body: ReasonIn, actor: Actor = Depends(require("policy.approve")), db: Session = Depends(get_db, scope="function")):
    return _product(db, product_svc.retire(db, actor, product_id, body.reason))


# ------------------------------------------------------------------------------------------------ contracts


class PreviewIn(Strict):
    customer_id: uuid.UUID
    item_ids: list[uuid.UUID] = Field(min_length=1)
    loan_product_id: uuid.UUID
    principal: DecimalStr
    start_date: date | None = None


@router.post("/calculations/preview", tags=["Loan Calculations"])
def calc_preview(body: PreviewIn, actor: Actor = Depends(require("contract.create")), db: Session = Depends(get_db, scope="function")):
    return svc.preview(db, actor, body.customer_id, body.item_ids, body.loan_product_id, body.principal, body.start_date)


@router.post("/contracts", status_code=201, tags=["Contracts"])
def create_contract(body: PreviewIn, actor: Actor = Depends(require("contract.create")), db: Session = Depends(get_db, scope="function")):
    c, pv = svc.create_draft(db, actor, body.customer_id, body.item_ids, body.loan_product_id, body.principal, body.start_date)
    return {**svc.serialize(db, actor, c), "preview": pv}


@router.get("/contracts", tags=["Contracts"])
def list_contracts(status: str | None = None, condition: str | None = Query(None, pattern="^(CURRENT|MATURED|IN_GRACE|OVERDUE)$"),
                   q: str | None = Query(None, max_length=100), customer_id: uuid.UUID | None = None,
                   maturity_from: date | None = None, maturity_to: date | None = None, params: PageParams = Depends(),
                   actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    stmt = svc.list_query(actor, status, condition, q, customer_id, maturity_from, maturity_to)
    return paginate(db, stmt, params, lambda c: svc.serialize(db, actor, c),
                    {"created_at": PawnContract.created_at, "maturity_date": PawnContract.maturity_date,
                     "principal": PawnContract.requested_principal, "contract_number": PawnContract.contract_number},
                    PawnContract.created_at.desc())


@router.get("/contracts/lookup", tags=["Contracts"])
def lookup(code: str = Query(min_length=2, max_length=60), actor: Actor = Depends(require("contract.view")),
           db: Session = Depends(get_db, scope="function")):
    c = svc.find(db, actor, code)
    if c is None:
        raise not_found("Contract")
    return svc.serialize(db, actor, c, with_quote=True)


@router.get("/contracts/{contract_id}", tags=["Contracts"])
def contract_detail(contract_id: uuid.UUID, actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    return svc.detail(db, actor, contract_id)


class SubmitIn(Strict):
    reason: str | None = Field(default=None, max_length=1000)


@router.post("/contracts/{contract_id}/submit", tags=["Contracts"])
def submit_contract(contract_id: uuid.UUID, body: SubmitIn, actor: Actor = Depends(require("contract.create")),
                    db: Session = Depends(get_db, scope="function")):
    return svc.serialize(db, actor, svc.submit(db, actor, contract_id, body.reason))


class ActivateIn(Strict):
    method: str
    cashier_session_id: uuid.UUID | None = None
    reference: str | None = Field(default=None, max_length=100)


@router.post("/contracts/{contract_id}/activate", status_code=201, tags=["Disbursement"])
def activate(contract_id: uuid.UUID, body: ActivateIn, request: Request, key: str = Depends(idempotency_key),
             actor: Actor = Depends(require("loan.disburse")), db: Session = Depends(get_db, scope="function")):
    replay = idem.begin(db, actor, key, request.url.path, body.model_dump())
    if replay:
        return replay
    result = svc.activate(db, actor, contract_id, body.method, body.cashier_session_id, body.reference)
    return idem.finish(db, actor, key, 201, result)


@router.post("/contracts/{contract_id}/cancel", tags=["Contracts"])
def cancel_contract(contract_id: uuid.UUID, body: ReasonIn, actor: Actor = Depends(require("contract.cancel")),
                    db: Session = Depends(get_db, scope="function")):
    return svc.serialize(db, actor, svc.cancel(db, actor, contract_id, body.reason))


@router.get("/contracts/{contract_id}/quote", tags=["Loan Calculations"])
def contract_quote(contract_id: uuid.UUID, as_of: date | None = None, method: str | None = None,
                   actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    return svc.quote(db, actor, contract_id, as_of, cash_method=(method == "CASH"))


@router.get("/contracts/{contract_id}/ledger", tags=["Contracts"])
def contract_ledger(contract_id: uuid.UUID, actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    return svc.ledger_view(db, actor, contract_id)


@router.get("/contracts/{contract_id}/timeline", tags=["Contracts"])
def contract_timeline(contract_id: uuid.UUID, actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    return svc.timeline(db, actor, contract_id)


class AmendmentIn(Strict):
    type: str = Field(pattern="^(RATE_CHANGE|GRACE_CHANGE|ITEM_CORRECTION)$")
    changes: dict
    effective_from: date
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/contracts/{contract_id}/amendments", status_code=201, tags=["Contracts"])
def request_amendment(contract_id: uuid.UUID, body: AmendmentIn, actor: Actor = Depends(require("contract.amend.request")),
                      db: Session = Depends(get_db, scope="function")):
    """FR-CTR-011: creates a CONTRACT_AMENDMENT approval request; nothing changes until it is approved."""
    am, req = amend_svc.request(db, actor, contract_id, body.type, body.changes, body.effective_from, body.reason)
    return {"amendment_id": str(am.id), "approval_request_id": str(req.id), "request_number": req.request_number,
            "status": req.status}


@router.get("/contracts/{contract_id}/amendments", tags=["Contracts"])
def list_amendments(contract_id: uuid.UUID, actor: Actor = Depends(require("contract.view")),
                    db: Session = Depends(get_db, scope="function")):
    return amend_svc.history(db, actor, contract_id)


class WaiverIn(Strict):
    fee_code: str
    amount: DecimalStr
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/contracts/{contract_id}/fee-waivers", status_code=201, tags=["Repayments"])
def fee_waiver(contract_id: uuid.UUID, body: WaiverIn, actor: Actor = Depends(require("fee.waive.request")),
               db: Session = Depends(get_db, scope="function")):
    req = pay_svc.request_waiver(db, actor, contract_id, body.fee_code, body.amount, body.reason)
    return {"approval_request_id": str(req.id), "status": req.status}


# ------------------------------------------------------------------------------------------------ payments


class PaymentIn(Strict):
    amount: DecimalStr
    currency: str = Field(min_length=3, max_length=3)
    method: str
    reference: str | None = Field(default=None, max_length=100)
    cashier_session_id: uuid.UUID | None = None
    expected_payoff: DecimalStr | None = None
    duplicate_confirmation_reason: str | None = Field(default=None, max_length=500)


def _post(db, actor, request, key, contract_id, body: PaymentIn, payment_type: str):
    replay = idem.begin(db, actor, key, request.url.path, body.model_dump())
    if replay:
        return replay
    result = pay_svc.post_payment(db, actor, contract_id, body.amount, body.currency, body.method, body.reference,
                                  body.cashier_session_id, key, payment_type, body.expected_payoff,
                                  body.duplicate_confirmation_reason)
    return idem.finish(db, actor, key, 201, result)


@router.post("/contracts/{contract_id}/payments", status_code=201, tags=["Repayments"])
def post_payment(contract_id: uuid.UUID, body: PaymentIn, request: Request, key: str = Depends(idempotency_key),
                 actor: Actor = Depends(require("payment.record")), db: Session = Depends(get_db, scope="function")):
    return _post(db, actor, request, key, contract_id, body, "REPAYMENT")


@router.post("/contracts/{contract_id}/redeem", status_code=201, tags=["Redemption"])
def redeem(contract_id: uuid.UUID, body: PaymentIn, request: Request, key: str = Depends(idempotency_key),
           actor: Actor = Depends(require("payment.record")), db: Session = Depends(get_db, scope="function")):
    return _post(db, actor, request, key, contract_id, body, "REDEMPTION")


@router.get("/payments", tags=["Repayments"])
def list_payments(contract_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
                  method: str | None = None, status: str | None = None, cashier_id: uuid.UUID | None = None,
                  payment_type: str | None = None, q: str | None = None, params: PageParams = Depends(),
                  actor: Actor = Depends(require("payment.view")), db: Session = Depends(get_db, scope="function")):
    stmt = pay_svc.list_query(actor, contract_id, date_from, date_to, method, status, cashier_id, payment_type, q)
    return paginate(db, stmt, params, lambda p: pay_svc.serialize(db, p),
                    {"business_date": Payment.business_date, "amount": Payment.amount, "received_at": Payment.received_at},
                    Payment.received_at.desc())


@router.get("/payments/{payment_id}", tags=["Repayments"])
def get_payment(payment_id: uuid.UUID, actor: Actor = Depends(require("payment.view")), db: Session = Depends(get_db, scope="function")):
    p = db.get(Payment, payment_id)
    if p is None or p.branch_id not in actor.branch_ids:
        raise not_found("Payment")
    return pay_svc.serialize(db, p)


class ReversalIn(Strict):
    reason: str = Field(min_length=3, max_length=1000)
    incident_note: str | None = Field(default=None, max_length=2000)


@router.post("/payments/{payment_id}/reversal-requests", status_code=201, tags=["Payment Reversals"])
def request_reversal(payment_id: uuid.UUID, body: ReversalIn, request: Request, key: str = Depends(idempotency_key),
                     actor: Actor = Depends(require("payment.reverse.request")), db: Session = Depends(get_db, scope="function")):
    replay = idem.begin(db, actor, key, request.url.path, body.model_dump())
    if replay:
        return replay
    req = pay_svc.request_reversal(db, actor, payment_id, body.reason, body.incident_note)
    return idem.finish(db, actor, key, 201, {"approval_request_id": str(req.id), "status": req.status})


class RefundIn(Strict):
    contract_id: uuid.UUID
    amount: DecimalStr
    method: str
    reason: str = Field(min_length=3, max_length=1000)
    liability_id: uuid.UUID | None = None


def _refund(db, r: Refund) -> dict:
    c = db.get(PawnContract, r.contract_id)
    return row(r, ["id", "refund_number", "contract_id", "amount", "currency", "source", "method", "reference", "reason",
                   "status", "approval_request_id", "created_at", "completed_at"], contract_number=c.contract_number)


@router.get("/refunds", tags=["Payment Reversals"])
def list_refunds(status: str | None = None, contract_id: uuid.UUID | None = None, params: PageParams = Depends(),
                 actor: Actor = Depends(require("payment.view")), db: Session = Depends(get_db, scope="function")):
    stmt = select(Refund).where(Refund.branch_id.in_(actor.branch_ids))
    if status:
        stmt = stmt.where(Refund.status.in_(status.split(",")))
    if contract_id:
        stmt = stmt.where(Refund.contract_id == contract_id)
    return paginate(db, stmt, params, lambda r: _refund(db, r), None, Refund.created_at.desc())


@router.post("/refunds", status_code=201, tags=["Payment Reversals"])
def request_refund(body: RefundIn, request: Request, key: str = Depends(idempotency_key),
                   actor: Actor = Depends(require("refund.request")), db: Session = Depends(get_db, scope="function")):
    replay = idem.begin(db, actor, key, request.url.path, body.model_dump())
    if replay:
        return replay
    r = pay_svc.request_refund(db, actor, body.contract_id, body.amount, body.method, body.reason, body.liability_id)
    return idem.finish(db, actor, key, 201, _refund(db, r))


class RefundCompleteIn(Strict):
    method: str
    cashier_session_id: uuid.UUID | None = None
    reference: str | None = None


@router.post("/refunds/{refund_id}/complete", tags=["Payment Reversals"])
def complete_refund(refund_id: uuid.UUID, body: RefundCompleteIn, request: Request, key: str = Depends(idempotency_key),
                    actor: Actor = Depends(require("refund.complete")), db: Session = Depends(get_db, scope="function")):
    replay = idem.begin(db, actor, key, request.url.path, body.model_dump())
    if replay:
        return replay
    r = pay_svc.complete_refund(db, actor, refund_id, body.method, body.cashier_session_id, body.reference)
    return idem.finish(db, actor, key, 200, _refund(db, r))


# ------------------------------------------------------------------------------------------------ renewals


@router.get("/contracts/{contract_id}/renewal-quote", tags=["Renewals"])
def renewal_quote(contract_id: uuid.UUID, as_of: date | None = None, principal_reduction: DecimalStr = ZERO,
                  capitalise: bool = False, method: str | None = None, actor: Actor = Depends(require("contract.view")),
                  db: Session = Depends(get_db, scope="function")):
    return ren_svc.quote(db, actor, contract_id, as_of, principal_reduction, capitalise, method == "CASH")


class ReappraisalIn(Strict):
    condition_grade: str = Field(pattern="^(NEW|EXCELLENT|GOOD|FAIR|POOR|DAMAGED)$")
    condition_notes: str | None = Field(default=None, max_length=2000)
    market_value: DecimalStr
    assessed_value: DecimalStr
    valuation_basis: str = Field(min_length=3, max_length=2000)


@router.post("/contracts/{contract_id}/items/{item_id}/reappraisals", status_code=201, tags=["Renewals"])
def reappraise(contract_id: uuid.UUID, item_id: uuid.UUID, body: ReappraisalIn, actor: Actor = Depends(require("item.create")),
               db: Session = Depends(get_db, scope="function")):
    """FR-REN-007: new appraisal recorded for renewal; original appraisal records are never altered."""
    rec = ren_svc.reappraise(db, actor, contract_id, item_id, body.model_dump())
    return {"id": str(rec.id), "item_id": str(rec.item_id), "assessed_value": str(rec.assessed_value),
            "market_value": str(rec.market_value), "business_date": rec.business_date.isoformat()}


class RenewalIn(Strict):
    amount: DecimalStr
    method: str
    reference: str | None = None
    cashier_session_id: uuid.UUID | None = None
    principal_reduction: DecimalStr = ZERO
    capitalise: bool = False


@router.post("/contracts/{contract_id}/renewals", status_code=201, tags=["Renewals"])
def post_renewal(contract_id: uuid.UUID, body: RenewalIn, request: Request, key: str = Depends(idempotency_key),
                 actor: Actor = Depends(require("renewal.record")), db: Session = Depends(get_db, scope="function")):
    replay = idem.begin(db, actor, key, request.url.path, body.model_dump())
    if replay:
        return replay
    result = ren_svc.post(db, actor, contract_id, body.amount, body.method, body.reference, body.cashier_session_id, key,
                          body.principal_reduction, body.capitalise)
    return idem.finish(db, actor, key, 201, result)


@router.get("/contracts/{contract_id}/renewals", tags=["Renewals"])
def renewal_history(contract_id: uuid.UUID, actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    return ren_svc.history(db, actor, contract_id)


@router.post("/contracts/{contract_id}/renewal-exception-requests", status_code=201, tags=["Renewals"])
def renewal_exception(contract_id: uuid.UUID, body: ReasonIn,
                      actor: Actor = Depends(require("renewal.record", "contract.create", "collections.record", any_of=True)),
                      db: Session = Depends(get_db, scope="function")):
    req = ren_svc.request_exception(db, actor, contract_id, body.reason)
    return {"approval_request_id": str(req.id)}


# ------------------------------------------------------------------------------------------------ release


@router.get("/contracts/{contract_id}/release-readiness", tags=["Redemption"])
def release_readiness(contract_id: uuid.UUID, actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    return red_svc.readiness(db, actor, svc.get(db, actor, contract_id))


class Verification(Strict):
    identity_checked: bool
    id_matches_record: bool = False
    notes: str | None = None


class ReleaseIn(Strict):
    ticket_number: str | None = Field(default=None, max_length=60)
    lost_ticket: bool = False
    recipient_name: str = Field(min_length=2, max_length=200)
    recipient_id_type: str = Field(min_length=2, max_length=40)
    recipient_id_ref: str = Field(min_length=3, max_length=60)
    is_representative: bool = False
    authorisation_file_id: uuid.UUID | None = None
    verification: Verification
    condition_note: str | None = Field(default=None, max_length=1000)
    customer_acknowledged: bool = False
    sod_override_reason: str | None = Field(default=None, max_length=500)


@router.post("/contracts/{contract_id}/release", status_code=201, tags=["Redemption"])
def release(contract_id: uuid.UUID, body: ReleaseIn, request: Request, key: str = Depends(idempotency_key),
            actor: Actor = Depends(require("item.release")), db: Session = Depends(get_db, scope="function")):
    replay = idem.begin(db, actor, key, request.url.path, body.model_dump())
    if replay:
        return replay
    data = body.model_dump()
    data["verification"] = body.verification.model_dump()
    return idem.finish(db, actor, key, 201, red_svc.release(db, actor, contract_id, data))


class ExceptionReleaseIn(Strict):
    reason_category: str
    incident_note: str = Field(min_length=3, max_length=2000)
    write_off: bool = False


@router.post("/contracts/{contract_id}/exception-release-requests", status_code=201, tags=["Redemption"])
def exception_release(contract_id: uuid.UUID, body: ExceptionReleaseIn,
                      actor: Actor = Depends(require("item.release.exception.request")), db: Session = Depends(get_db, scope="function")):
    req = red_svc.request_exception(db, actor, contract_id, body.reason_category, body.incident_note, body.write_off)
    return {"approval_request_id": str(req.id)}


@router.get("/releases", tags=["Redemption"])
def releases(date_from: date | None = None, date_to: date | None = None, exception_only: bool = False,
             params: PageParams = Depends(), actor: Actor = Depends(require("contract.view")), db: Session = Depends(get_db, scope="function")):
    stmt = select(ItemRelease).join(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids))
    if date_from:
        stmt = stmt.where(ItemRelease.business_date >= date_from)
    if date_to:
        stmt = stmt.where(ItemRelease.business_date <= date_to)
    if exception_only:
        stmt = stmt.where(ItemRelease.is_exception.is_(True))

    def ser(r: ItemRelease):
        c = db.get(PawnContract, r.contract_id)
        return row(r, ["id", "release_number", "contract_id", "released_at", "business_date", "recipient_name",
                       "is_representative", "is_exception", "reversed", "condition_note"],
                   contract_number=c.contract_number, ticket_number=c.ticket_number)
    return paginate(db, stmt, params, ser, None, ItemRelease.released_at.desc())


@router.post("/releases/{release_id}/reverse", status_code=201, tags=["Redemption"])
def reverse_release(release_id: uuid.UUID, body: ReasonIn, actor: Actor = Depends(require("item.release.reverse")),
                    db: Session = Depends(get_db, scope="function")):
    req = red_svc.request_reversal(db, actor, release_id, body.reason)
    return {"approval_request_id": str(req.id)}
