"""Forfeiture review and disposal (FR-INV-006…010, BR-FOR-001…003, BR-DSP-001/002). Never automatic."""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calc import engine as E
from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError, invalid_state, not_found, rule
from app.core.money import ZERO, quantum, round_money
from app.core.numbering import next_number
from app.models.auth import ApprovalRequest
from app.models.contracts import (ContractItem, DisposalApproval, DisposalProceeds, ForfeitureReview, ItemDisposal,
                                  PawnContract)
from app.models.items import PawnItem
from app.services import approvals, cash, collections, contracts as contracts_svc, items as items_svc, jobs, ledger
from app.services import notifications
from app.services import settings as settings_svc


def open_review(db: Session, actor: Actor, contract_id: uuid.UUID, legal_check_reference: str | None, notes: str | None) -> ForfeitureReview:
    c = contracts_svc.get(db, actor, contract_id, lock=True)
    if c.status != "ACTIVE":
        raise invalid_state(f"Forfeiture review requires an Active contract (status {c.status})")
    policy = settings_svc.require(db, "forfeiture.policy")
    e = collections.forfeiture_eligibility(db, c, actor.business_date, policy)
    if not e["eligible"]:
        missing = [ch for ch in e["checks"] if not ch["ok"]]
        raise rule(missing[0]["rule_id"], "Not eligible for forfeiture review: " + "; ".join(m["message"] for m in missing),
                   missing=missing)
    if policy.get("legal_check_required", True) and not (legal_check_reference and legal_check_reference.strip()):
        raise rule("BR-FOR-001", "A legal-check confirmation reference is required")
    for _, it in contracts_svc.contract_items(db, c.id):
        if items_svc.open_incident(db, it.id):
            raise rule("BR-ITM-006", f"Item {it.item_number} has an open incident")
    rev = ForfeitureReview(contract_id=c.id, eligibility_snapshot=e, legal_check_confirmed_by=actor.user_id,
                           legal_check_reference=legal_check_reference, notes=notes, requested_by=actor.user_id)
    db.add(rev)
    db.flush()
    q = contracts_svc.quote(db, actor, c.id)
    req = approvals.create(db, actor, "FORFEITURE", "forfeiture_review", rev.id,
                           f"Forfeit {c.contract_number} (outstanding {q['total']} {c.currency})", notes or "Forfeiture review",
                           amount=Decimal(q["total"]), currency=c.currency,
                           payload={"contract_id": str(c.id), "eligibility": e, "legal_check_reference": legal_check_reference})
    rev.approval_request_id = req.id
    c.status = "FORFEITURE_REVIEW"
    audit(db, actor, "forfeiture.review.open", entity_type="contract", entity_id=c.id, contract_id=c.id,
          approval_request_id=req.id, after={"review_id": str(rev.id), "legal_check_reference": legal_check_reference})
    return rev


def _exec_forfeiture(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    rev = db.execute(select(ForfeitureReview).where(ForfeitureReview.id == req.entity_id).with_for_update()).scalar_one()
    c = db.execute(select(PawnContract).where(PawnContract.id == rev.contract_id).with_for_update()).scalar_one()
    if rev.status != "OPEN" or c.status != "FORFEITURE_REVIEW":
        raise invalid_state("Review is no longer open (a payment may have cancelled it)")
    policy = settings_svc.require(db, "forfeiture.policy")
    e = collections.forfeiture_eligibility(db, c, actor.business_date, policy)
    if not e["eligible"]:   # TST-052: approval blocked if any required notice or waiting period is missing
        raise rule("BR-FOR-001", "Eligibility no longer met: " + "; ".join(ch["message"] for ch in e["checks"] if not ch["ok"]))
    terms = ledger.current_terms(db, c)
    q = E.quote(ledger.engine_terms(terms), ledger.state(db, c, terms), actor.business_date)
    qn = quantum(c.currency)
    rev.outstanding_at_forfeiture = {"as_of": actor.business_date.isoformat(), "principal": str(q.principal.quantize(qn)),
                                     "interest": str((q.interest_posted + q.interest_accrued).quantize(qn)),
                                     "fees": str(q.fees_due.quantize(qn)),
                                     "overdue": str((q.overdue_posted + q.overdue_accrued).quantize(qn)),
                                     "total": str(q.payoff.quantize(qn))}
    rev.status, rev.decided_at = "APPROVED", datetime.now(timezone.utc)
    c.status, c.closed_at = "FORFEITED", datetime.now(timezone.utc)
    for ci, it in contracts_svc.contract_items(db, c.id):
        if ci.active:
            it = db.execute(select(PawnItem).where(PawnItem.id == it.id).with_for_update()).scalar_one()
            prev = items_svc.transition(it, "FORFEITED")
            items_svc.record_movement(db, actor, it, "FORFEIT", it.current_location_id, f"Forfeited under {c.contract_number}",
                                      "forfeiture_review", rev.id, prev)
    audit(db, actor, "forfeiture.approve", entity_type="contract", entity_id=c.id, contract_id=c.id,
          approval_request_id=req.id, after=rev.outstanding_at_forfeiture)
    return {"contract_status": c.status, "outstanding": rev.outstanding_at_forfeiture}


def _reject_forfeiture(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    rev = db.execute(select(ForfeitureReview).where(ForfeitureReview.id == req.entity_id).with_for_update()).scalar_one()
    c = db.execute(select(PawnContract).where(PawnContract.id == rev.contract_id).with_for_update()).scalar_one()
    if rev.status == "OPEN":
        rev.status, rev.decided_at = "REJECTED", datetime.now(timezone.utc)
    if c.status == "FORFEITURE_REVIEW":
        c.status = "ACTIVE"
    return {"contract_status": c.status}


# ------------------------------------------------------------------------------------------------ disposal


def request_disposal(db: Session, actor: Actor, item_id: uuid.UUID, method: str, minimum_price: Decimal,
                     valuation_basis: str, reason: str) -> DisposalApproval:
    item = items_svc.get(db, actor, item_id, lock=True)
    if item.status != "FORFEITED":
        raise ApiError(409, "INVALID_STATE", "Only forfeited items can be disposed of (BR-DSP-001)")
    methods = settings_svc.require(db, "disposal.methods")
    if method not in methods:
        raise rule("BR-DSP-001", f"Disposal method {method} is not permitted by policy")
    if items_svc.open_incident(db, item.id):
        raise rule("BR-ITM-006", "Item has an open incident")
    if db.execute(select(DisposalApproval.id).where(DisposalApproval.item_id == item.id,
                                                    DisposalApproval.status.in_(("PENDING", "APPROVED")))).first():
        raise invalid_state("A disposal approval is already pending or active for this item")
    contract_id = db.execute(select(ContractItem.contract_id).where(ContractItem.item_id == item.id,
                                                                    ContractItem.active.is_(True))).scalar_one()
    minimum_price = round_money(minimum_price, item.currency)
    da = DisposalApproval(item_id=item.id, contract_id=contract_id, method=method, minimum_price=minimum_price,
                          valuation_basis=valuation_basis, approval_request_id=uuid.uuid4(), requested_by=actor.user_id)
    req = approvals.create(db, actor, "DISPOSAL", "item", item.id,
                           f"Dispose of {item.item_number} by {method.replace('_', ' ').lower()} (minimum {minimum_price} {item.currency})",
                           reason, amount=minimum_price, currency=item.currency,
                           payload={"method": method, "minimum_price": str(minimum_price), "valuation_basis": valuation_basis})
    da.approval_request_id = req.id
    db.add(da)
    db.flush()
    audit(db, actor, "disposal.request", entity_type="item", entity_id=item.id, approval_request_id=req.id,
          after={"method": method, "minimum_price": minimum_price})
    return da


def _exec_disposal(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    da = db.execute(select(DisposalApproval).where(DisposalApproval.approval_request_id == req.id).with_for_update()).scalar_one()
    item = db.execute(select(PawnItem).where(PawnItem.id == da.item_id).with_for_update()).scalar_one()
    da.status = "APPROVED"
    items_svc.transition(item, "DISPOSAL_APPROVED")
    audit(db, actor, "disposal.approve", entity_type="item", entity_id=item.id, approval_request_id=req.id)
    notifications.notify_permission(db, item.branch_id, "disposal.record", "DISPOSAL_APPROVAL",
                                    f"Disposal approved for {item.item_number}", link=f"/forfeiture/disposals",
                                    dedupe_key=f"disposal:{da.id}")
    return {"item_status": item.status}


def _reject_disposal(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    da = db.execute(select(DisposalApproval).where(DisposalApproval.approval_request_id == req.id)).scalar_one_or_none()
    if da and da.status == "PENDING":
        da.status = "REJECTED"
    return {}


def record_disposal(db: Session, actor: Actor, item_id: uuid.UUID, data: dict) -> dict:
    """FR-INV-009: disposal, proceeds through session or non-cash reference, surplus/deficit snapshot."""
    item = items_svc.get(db, actor, item_id, lock=True)
    if item.status != "DISPOSAL_APPROVED":
        raise ApiError(409, "INVALID_STATE", "Disposal has not been approved for this item")
    da = db.execute(select(DisposalApproval).where(DisposalApproval.item_id == item.id, DisposalApproval.status == "APPROVED")
                    .with_for_update()).scalar_one()
    sale_price = round_money(data["sale_price"], item.currency)
    costs = round_money(data.get("costs") or ZERO, item.currency)
    if sale_price < da.minimum_price:
        raise rule("BR-DSP-001", f"Sale price {sale_price} is below the approved minimum {da.minimum_price}; a new approval is required")
    if costs > sale_price:
        raise ApiError(422, "VALIDATION_ERROR", "Costs cannot exceed the sale price")
    method = data["proceeds_method"]
    from app.services import payments as payments_svc
    payments_svc.check_method(db, method, data.get("reference"))
    proceeds = sale_price - costs
    rev = db.execute(select(ForfeitureReview).where(ForfeitureReview.contract_id == da.contract_id,
                                                    ForfeitureReview.status == "APPROVED")).scalar_one()
    outstanding = Decimal(rev.outstanding_at_forfeiture["total"])
    # RPT-11: apportion the outstanding balance by assessed value for multi-item contracts
    pledged = db.execute(select(ContractItem).where(ContractItem.contract_id == da.contract_id)).scalars().all()
    total_value = sum((ci.assessed_value_at_pledge for ci in pledged), ZERO)
    share = next(ci.assessed_value_at_pledge for ci in pledged if ci.item_id == item.id)
    apportioned = round_money(outstanding * share / total_value, item.currency) if total_value else outstanding
    surplus = proceeds - apportioned
    handling = settings_svc.get(db, "disposal.surplus_handling") or "PENDING_POLICY"
    session = cash.open_session_for(db, actor, data.get("cashier_session_id"), item.currency) if method == "CASH" and proceeds > 0 else None
    disp = ItemDisposal(item_id=item.id, disposal_number=next_number(db, item.branch_id, "disposal", actor.business_date),
                        disposal_approval_id=da.id, disposed_at=data.get("disposed_at") or actor.business_date,
                        method=da.method, buyer_details=data.get("buyer"), sale_price=sale_price, costs=costs,
                        handover_by=data.get("handover_by") or actor.user_id, recorded_by=actor.user_id)
    db.add(disp)
    db.flush()
    pr = DisposalProceeds(item_disposal_id=disp.id, amount=proceeds, currency=item.currency, method=method,
                          cashier_session_id=session.id if session else None, reference=data.get("reference"),
                          receipt_number=next_number(db, item.branch_id, "receipt", actor.business_date),
                          outstanding_apportioned=apportioned, surplus_deficit=surplus,
                          calculation_detail={"sale_price": str(sale_price), "costs": str(costs), "proceeds": str(proceeds),
                                              "outstanding_at_forfeiture": str(outstanding), "assessed_share": str(share),
                                              "assessed_total": str(total_value), "apportioned": str(apportioned),
                                              "formula": "surplus = proceeds − costs − outstanding at forfeiture (apportioned)"},
                          surplus_handling=handling if surplus > 0 else ("DEFICIT" if surplus < 0 else "NONE"),
                          recorded_by=actor.user_id)
    db.add(pr)
    db.flush()
    if session is not None:
        cash.add_movement(db, actor, session, "IN", "DISPOSAL_PROCEEDS", proceeds, "DISPOSAL", disp.id, da.contract_id,
                          pr.receipt_number)
    prev = items_svc.transition(item, "DISPOSED")
    items_svc.record_movement(db, actor, item, "DISPOSAL_HANDOVER", None, f"Disposed ({disp.disposal_number})", "disposal",
                              disp.id, prev)
    da.status = "USED"
    jobs.enqueue(db, "documents.disposal", {"disposal_id": str(disp.id), "user_id": str(actor.user_id)}, f"docs:disposal:{disp.id}")
    audit(db, actor, "disposal.record", entity_type="item", entity_id=item.id, contract_id=da.contract_id, amount=proceeds,
          after={"disposal_number": disp.disposal_number, "sale_price": sale_price, "costs": costs,
                 "surplus_deficit": surplus, "surplus_handling": pr.surplus_handling})
    return {"disposal_number": disp.disposal_number, "receipt_number": pr.receipt_number, "proceeds": str(proceeds),
            "outstanding_apportioned": str(apportioned), "surplus_deficit": str(surplus),
            "surplus_handling": pr.surplus_handling, "calculation": pr.calculation_detail}


approvals.register("FORFEITURE", _exec_forfeiture, _reject_forfeiture, link=lambda r: "/forfeiture")
approvals.register("DISPOSAL", _exec_disposal, _reject_disposal, link=lambda r: f"/items/{r.entity_id}")
