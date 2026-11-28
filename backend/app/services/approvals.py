"""Common approval workflow (FR-AUTH-012, BR-AUT-002).

A request is created by a domain service; the decision is made by a different user holding the request type's
approval permission and amount band. Approval and execution run in the same transaction (AC3).
Executors are registered by domain modules: EXECUTORS[type](db, actor, request) -> dict.
"""
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError, not_found
from app.core.numbering import next_number
from app.core.permissions import APPROVAL_PERMISSION
from app.models.auth import ApprovalDecision, ApprovalRequest
from app.services import notifications

Executor = Callable[[Session, Actor, ApprovalRequest], dict]
EXECUTORS: dict[str, Executor] = {}
REJECTORS: dict[str, Executor] = {}
LINKS: dict[str, Callable[[ApprovalRequest], str]] = {}


def register(request_type: str, execute: Executor, reject: Executor | None = None,
             link: Callable[[ApprovalRequest], str] | None = None):
    EXECUTORS[request_type] = execute
    if reject:
        REJECTORS[request_type] = reject
    if link:
        LINKS[request_type] = link


def required_approvals(db: Session, request_type: str, amount: Decimal | None, currency: str | None) -> int:
    """FR-CFG-005: the number of distinct approvers the matching rules ask for (highest wins; default one)."""
    from app.services import settings as settings_svc
    need = 1
    for r in settings_svc.get(db, "approval.multi_approver_rules", []) or []:
        if r["request_type"] != request_type:
            continue
        if r.get("currency") and r["currency"] != currency:
            continue
        if r.get("min_amount") is not None and (amount is None or Decimal(amount) < Decimal(r["min_amount"])):
            continue
        need = max(need, int(r["approvers"]))
    return need


def approvals_of(db: Session, request_id: uuid.UUID) -> list[ApprovalDecision]:
    return list(db.execute(select(ApprovalDecision).where(ApprovalDecision.request_id == request_id)
                           .order_by(ApprovalDecision.sequence)).scalars())


def create(db: Session, actor: Actor, request_type: str, entity_type: str, entity_id: uuid.UUID, action: str,
           reason: str, *, amount: Decimal | None = None, currency: str | None = None, payload: dict | None = None,
           exclude: list[uuid.UUID] | None = None, branch_id: uuid.UUID | None = None) -> ApprovalRequest:
    if not reason or len(reason.strip()) < 3:
        raise ApiError(422, "VALIDATION_ERROR", "A reason is required for approval requests",
                       errors=[{"field": "reason", "message": "Required"}])
    existing = db.execute(select(ApprovalRequest).where(
        ApprovalRequest.request_type == request_type, ApprovalRequest.entity_type == entity_type,
        ApprovalRequest.entity_id == entity_id, ApprovalRequest.status == "PENDING")).scalar_one_or_none()
    if existing:
        raise ApiError(409, "INVALID_STATE", f"A {request_type.replace('_', ' ').lower()} request is already pending",
                       extra={"approval_request_id": str(existing.id)})
    bid = branch_id or actor.branch_id
    excluded = {str(actor.user_id)} | {str(u) for u in (exclude or []) if u}
    req = ApprovalRequest(branch_id=bid, request_number=next_number(db, bid, "approval", actor.business_date),
                          request_type=request_type, entity_type=entity_type, entity_id=entity_id, action=action,
                          amount=amount, currency=currency, reason=reason.strip(), payload=payload or {},
                          requested_by=actor.user_id, excluded_approvers=sorted(excluded),
                          required_approvals=required_approvals(db, request_type, amount, currency))
    db.add(req)
    db.flush()
    audit(db, actor, "approval.request", entity_type=entity_type, entity_id=entity_id, approval_request_id=req.id,
          after={"type": request_type, "action": action, "amount": amount, "payload": payload,
                 "required_approvals": req.required_approvals}, reason=reason,
          amount=amount)
    perm = APPROVAL_PERMISSION[request_type]
    notifications.notify_permission(
        db, bid, perm, "PENDING_APPROVAL", f"Approval needed: {action}", f"{req.request_number} — {reason[:300]}",
        link=f"/approvals/{req.id}", severity="WARNING", dedupe_key=f"approval:{req.id}",
        exclude=[uuid.UUID(u) for u in excluded])
    return req


def check_can_decide(actor: Actor, req: ApprovalRequest) -> None:
    perm = APPROVAL_PERMISSION[req.request_type]
    if not actor.can(perm):
        raise ApiError(403, "PERMISSION_DENIED", f"Deciding {req.request_type} requests requires {perm}")
    if str(actor.user_id) == str(req.requested_by) or str(actor.user_id) in (req.excluded_approvers or []):
        raise ApiError(403, "SELF_APPROVAL_NOT_ALLOWED",
                       "You cannot approve a request you raised or a transaction you created (BR-AUT-002)",
                       rule_id="BR-AUT-002")
    band = actor.band(perm)
    if req.amount is not None and band is not None and Decimal(req.amount) > band:
        raise ApiError(403, "PERMISSION_DENIED", f"Amount {req.amount} exceeds your approval band of {band}")
    if (req.payload or {}).get("requires_owner") and "OWNER" not in actor.roles:
        raise ApiError(403, "PERMISSION_DENIED", "This request requires approval by the business owner",
                       rule_id=req.payload.get("requires_owner_rule"))


def decide(db: Session, actor: Actor, request_id: uuid.UUID, decision: str, note: str | None) -> ApprovalRequest:
    req = db.execute(select(ApprovalRequest).where(ApprovalRequest.id == request_id).with_for_update()).scalar_one_or_none()
    if req is None or (actor.branch_ids and req.branch_id not in actor.branch_ids):
        raise not_found("Approval request")
    if req.status != "PENDING":
        raise ApiError(409, "INVALID_STATE", f"Request is {req.status.lower()}, not pending")
    if decision not in ("APPROVE", "REJECT"):
        raise ApiError(422, "VALIDATION_ERROR", "Decision must be APPROVE or REJECT")
    check_can_decide(actor, req)
    if decision == "REJECT" and not (note and note.strip()):
        raise ApiError(422, "VALIDATION_ERROR", "A rejection reason is required",
                       errors=[{"field": "note", "message": "Required"}])
    now = datetime.now(timezone.utc)
    given = approvals_of(db, req.id)
    if any(str(d.user_id) == str(actor.user_id) for d in given):
        raise ApiError(409, "ALREADY_APPROVED", "You have already approved this request; another approver is needed",
                       rule_id="FR-CFG-005")
    if decision == "APPROVE":
        db.add(ApprovalDecision(request_id=req.id, user_id=actor.user_id, sequence=len(given) + 1,
                                note=(note or "").strip() or None, decided_at=now))
        db.flush()
        if len(given) + 1 < (req.required_approvals or 1):
            audit(db, actor, "approval.partial", entity_type=req.entity_type, entity_id=req.entity_id,
                  approval_request_id=req.id, after={"type": req.request_type, "approvals": len(given) + 1,
                                                     "required": req.required_approvals}, reason=note, amount=req.amount)
            notifications.notify_permission(
                db, req.branch_id, APPROVAL_PERMISSION[req.request_type], "PENDING_APPROVAL",
                f"Further approval needed: {req.action}",
                f"{req.request_number} — {len(given) + 1} of {req.required_approvals} approvals",
                link=f"/approvals/{req.id}", severity="WARNING", dedupe_key=f"approval:{req.id}:{len(given) + 1}",
                exclude=[uuid.UUID(u) for u in (req.excluded_approvers or [])] + [d.user_id for d in given] + [actor.user_id])
            return req
    req.decided_by, req.decided_at, req.decision_note = actor.user_id, now, (note or "").strip() or None
    if decision == "APPROVE":
        req.status = "APPROVED"
        db.flush()
        executor = EXECUTORS.get(f"{req.request_type}:{req.entity_type}") or EXECUTORS.get(req.request_type)
        result = executor(db, actor, req) if executor else {}
        req.status, req.executed_at, req.execution_result = "EXECUTED", now, result or {}
    else:
        req.status = "REJECTED"
        db.flush()
        rejector = REJECTORS.get(f"{req.request_type}:{req.entity_type}") or REJECTORS.get(req.request_type)
        req.execution_result = (rejector(db, actor, req) if rejector else {}) or {}
    audit(db, actor, f"approval.{decision.lower()}", entity_type=req.entity_type, entity_id=req.entity_id,
          approval_request_id=req.id, after={"type": req.request_type, "status": req.status,
                                             "result": req.execution_result}, reason=note, amount=req.amount)
    notifications.notify(db, req.branch_id, [req.requested_by], "APPROVAL_DECIDED",
                         f"{req.request_number} {req.status.lower()}: {req.action}", note or "",
                         link=f"/approvals/{req.id}", dedupe_key=f"decided:{req.id}")
    return req


def cancel(db: Session, actor: Actor, request_id: uuid.UUID, reason: str) -> ApprovalRequest:
    req = db.execute(select(ApprovalRequest).where(ApprovalRequest.id == request_id).with_for_update()).scalar_one_or_none()
    if req is None:
        raise not_found("Approval request")
    if req.status != "PENDING":
        raise ApiError(409, "INVALID_STATE", "Only pending requests can be cancelled")
    if str(req.requested_by) != str(actor.user_id):
        raise ApiError(403, "PERMISSION_DENIED", "Only the requester can cancel a request")
    req.status, req.decision_note = "CANCELLED", reason
    rejector = REJECTORS.get(f"{req.request_type}:{req.entity_type}") or REJECTORS.get(req.request_type)
    if rejector:
        rejector(db, actor, req)
    audit(db, actor, "approval.cancel", entity_type=req.entity_type, entity_id=req.entity_id,
          approval_request_id=req.id, reason=reason)
    return req


def cancel_system(db: Session, actor: Actor, req: ApprovalRequest, reason: str) -> None:
    """Cancel a pending request as a side effect of another posting (e.g. BR-FOR-003)."""
    if req.status == "PENDING":
        req.status, req.decision_note = "CANCELLED", reason
        audit(db, actor, "approval.cancel", entity_type=req.entity_type, entity_id=req.entity_id,
              approval_request_id=req.id, reason=reason)


def pending_for(db: Session, entity_type: str, entity_id: uuid.UUID, request_type: str | None = None):
    q = select(ApprovalRequest).where(ApprovalRequest.entity_type == entity_type, ApprovalRequest.entity_id == entity_id,
                                      ApprovalRequest.status == "PENDING")
    if request_type:
        q = q.where(ApprovalRequest.request_type == request_type)
    return db.execute(q).scalars().all()
