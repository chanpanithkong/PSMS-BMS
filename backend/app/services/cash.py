"""Cashier sessions, cash movements, transfers, reconciliation (FR-CSH-001…010, BR-CSH-001…004)."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError, invalid_state, not_found, rule
from app.core.money import ZERO, round_money, to_decimal
from app.core.numbering import next_number
from app.models.cash import CashierSession, CashMovement, CashReconciliation, CashTransfer
from app.models.config import CashDrawer
from app.services import approvals, notifications
from app.services import settings as settings_svc

OPEN_STATES = ("OPEN", "REOPENED")
# sessions that block a new session for the same cashier or drawer
LIVE_STATES = OPEN_STATES + ("PENDING_APPROVAL", "PENDING_OPENING")


def expected_balance(db: Session, session_id: uuid.UUID) -> Decimal:
    s = db.get(CashierSession, session_id)
    rows = dict(db.execute(select(CashMovement.direction, func.coalesce(func.sum(CashMovement.amount), 0))
                           .where(CashMovement.session_id == session_id, CashMovement.purpose != "OVER_SHORT")
                           .group_by(CashMovement.direction)).all())
    return s.opening_amount + Decimal(rows.get("IN", 0)) - Decimal(rows.get("OUT", 0))


def actual_balance(db: Session, session_id: uuid.UUID) -> Decimal:
    s = db.get(CashierSession, session_id)
    rows = dict(db.execute(select(CashMovement.direction, func.coalesce(func.sum(CashMovement.amount), 0))
                           .where(CashMovement.session_id == session_id).group_by(CashMovement.direction)).all())
    return s.opening_amount + Decimal(rows.get("IN", 0)) - Decimal(rows.get("OUT", 0))


def open_session_for(db: Session, actor: Actor, session_id: uuid.UUID | None, currency: str, lock: bool = True) -> CashierSession:
    """BR-CSH-001: cash transactions require an open session owned by the posting cashier."""
    q = select(CashierSession).where(CashierSession.cashier_id == actor.user_id, CashierSession.status.in_(OPEN_STATES))
    if session_id:
        q = q.where(CashierSession.id == session_id)
    if lock:
        q = q.with_for_update()
    s = db.execute(q).scalar_one_or_none()
    if s is None:
        raise ApiError(409, "SESSION_NOT_OPEN", "You need an open cashier session for cash transactions",
                       rule_id="BR-CSH-001")
    if s.currency != currency:
        raise rule("BR-PAY-003", f"Session currency {s.currency} does not match transaction currency {currency}")
    return s


def add_movement(db: Session, actor: Actor, session: CashierSession, direction: str, purpose: str, amount: Decimal,
                 source_type: str, source_id: uuid.UUID | None, contract_id: uuid.UUID | None = None,
                 reference: str | None = None, check_cash: bool = True) -> CashMovement:
    if session.status not in OPEN_STATES:
        raise ApiError(409, "SESSION_NOT_OPEN", "Cashier session is closed", rule_id="FR-CSH-010")
    if amount <= 0:
        raise ApiError(422, "VALIDATION_ERROR", "Cash movement amount must be positive")
    if direction == "OUT" and check_cash:
        available = expected_balance(db, session.id)
        if amount > available:
            raise ApiError(422, "INSUFFICIENT_CASH", f"Drawer expected balance {available} is less than {amount}",
                           rule_id="FR-CSH-004")
    m = CashMovement(session_id=session.id, direction=direction, purpose=purpose, amount=amount, currency=session.currency,
                     source_type=source_type, source_id=source_id, contract_id=contract_id, reference=reference,
                     business_date=actor.business_date, user_id=actor.user_id)
    db.add(m)
    db.flush()
    return m


# ------------------------------------------------------------------------------------------------ drawers


def save_drawer(db: Session, actor: Actor, code: str, name: str, currency: str, is_active: bool = True,
                drawer_id: uuid.UUID | None = None) -> CashDrawer:
    enabled = settings_svc.require(db, "currency.enabled")
    if currency not in enabled:
        raise rule("OQ-06", f"Currency {currency} is not an enabled operating currency")
    if drawer_id:
        d = db.get(CashDrawer, drawer_id)
        if d is None:
            raise not_found("Drawer")
    else:
        if db.execute(select(CashDrawer.id).where(CashDrawer.branch_id == actor.branch_id, CashDrawer.code == code)).first():
            raise ApiError(409, "CONFLICT", "Drawer code exists")
        d = CashDrawer(branch_id=actor.branch_id, code=code)
        db.add(d)
    d.name, d.currency, d.is_active = name, currency, is_active
    db.flush()
    audit(db, actor, "cash.drawer.save", entity_type="cash_drawer", entity_id=d.id,
          after={"code": code, "currency": currency, "active": is_active})
    return d


# ------------------------------------------------------------------------------------------------ sessions


def _previous_closing(db: Session, drawer: CashDrawer) -> tuple[CashierSession, Decimal] | None:
    """The last closed session on this drawer and its accepted closing count (carried forward, FR-CSH-002)."""
    prev = db.execute(select(CashierSession).where(CashierSession.drawer_id == drawer.id, CashierSession.status == "CLOSED")
                      .order_by(CashierSession.closed_at.desc()).limit(1)).scalar_one_or_none()
    if prev is None:
        return None
    rec = db.execute(select(CashReconciliation).where(CashReconciliation.session_id == prev.id,
                                                      CashReconciliation.status.in_(("WITHIN_TOLERANCE", "APPROVED")))
                     .order_by(CashReconciliation.sequence.desc()).limit(1)).scalar_one_or_none()
    return (prev, rec.counted_amount) if rec else None


def open_session(db: Session, actor: Actor, drawer_id: uuid.UUID, opening_amount: Decimal, opening_source: str,
                 denominations: dict | None, note: str | None = None) -> CashierSession:
    """FR-CSH-001/002. The float is compared with its source: the previous closing count of the drawer, or the count
    of a second user for a vault float. A difference, or a float with no reference amount, needs manager approval
    before the session can post transactions."""
    d = db.get(CashDrawer, drawer_id)
    if d is None or d.branch_id not in actor.branch_ids or not d.is_active:
        raise ApiError(422, "VALIDATION_ERROR", "Drawer not found or inactive")
    if opening_amount < 0:
        raise ApiError(422, "VALIDATION_ERROR", "Opening amount must not be negative")
    if opening_source not in ("VAULT_TRANSFER", "PREVIOUS_CLOSING", "OTHER"):
        raise ApiError(422, "VALIDATION_ERROR", "Opening source must be VAULT_TRANSFER, PREVIOUS_CLOSING or OTHER")
    if db.execute(select(CashierSession.id).where(CashierSession.cashier_id == actor.user_id,
                                                  CashierSession.status.in_(LIVE_STATES))).first():
        raise ApiError(409, "INVALID_STATE", "You already have an open or pending session", rule_id="BR-CSH-001")
    if db.execute(select(CashierSession.id).where(CashierSession.drawer_id == d.id,
                                                  CashierSession.status.in_(LIVE_STATES))).first():
        raise ApiError(409, "INVALID_STATE", "This drawer already has an open or pending session", rule_id="BR-CSH-001")
    if denominations:
        total = sum(to_decimal(k) * int(v) for k, v in denominations.items())
        if total != opening_amount:
            raise ApiError(422, "VALIDATION_ERROR", f"Denomination total {total} does not equal opening amount {opening_amount}")
    expected, ref_id = None, None
    if opening_source == "PREVIOUS_CLOSING":
        prev = _previous_closing(db, d)
        if prev is None:
            raise rule("FR-CSH-001", f"Drawer {d.code} has no closed session with an accepted count to carry forward; "
                                     "choose vault transfer instead")
        ref_id, expected = prev[0].id, prev[1]
    if opening_source == "OTHER" and not (note and len(note.strip()) >= 3):
        raise ApiError(422, "VALIDATION_ERROR", "Explain where the float came from",
                       errors=[{"field": "note", "message": "Required for source OTHER"}])
    s = CashierSession(branch_id=actor.branch_id, session_number=next_number(db, actor.branch_id, "session", actor.business_date),
                       drawer_id=d.id, cashier_id=actor.user_id, currency=d.currency, business_date=actor.business_date,
                       opening_amount=round_money(opening_amount, d.currency), opening_source=opening_source,
                       opening_denominations=denominations, status="PENDING_OPENING", opening_expected_amount=expected,
                       opening_reference_session_id=ref_id, opening_note=(note or "").strip() or None)
    db.add(s)
    db.flush()
    confirm = bool(settings_svc.get(db, "cash.opening_confirmation_required", False))
    audit(db, actor, "cash.session.open", entity_type="cashier_session", entity_id=s.id,
          after={"drawer": d.code, "opening_amount": s.opening_amount, "source": opening_source, "expected": expected,
                 "confirmation_required": confirm}, amount=s.opening_amount, reason=s.opening_note)
    if confirm:
        notifications.notify_permission(db, s.branch_id, "cash.transfer.confirm", "CASH_OPENING",
                                        f"Confirm opening float of {s.session_number}",
                                        f"{s.opening_amount} {s.currency} on drawer {d.code}", link=f"/cashier/sessions/{s.id}",
                                        dedupe_key=f"opening:{s.id}", exclude=[actor.user_id])
    else:
        _evaluate_opening(db, actor, s)
    return s


def _evaluate_opening(db: Session, actor: Actor, s: CashierSession) -> None:
    """Opens the session, or sends the opening difference for manager approval (FR-CSH-001 AC2)."""
    if s.opening_source == "VAULT_TRANSFER" and s.opening_confirmed_amount is not None:
        s.opening_expected_amount = s.opening_confirmed_amount
    expected = s.opening_expected_amount
    tol = settings_svc.per_currency(db, "cash.difference_tolerance", s.currency)
    tol = tol if tol is not None else ZERO
    diff = None if expected is None else s.opening_amount - expected
    if s.opening_source == "OTHER":
        why = f"Opening float {s.opening_amount} {s.currency} has no vault or previous-closing reference: {s.opening_note}"
    elif diff is not None and abs(diff) > tol:
        why = (f"Opening float {s.opening_amount} differs from the {s.opening_source.replace('_', ' ').lower()} amount "
               f"{expected} by {diff:+} {s.currency}") + (f". Note: {s.opening_note}" if s.opening_note else "")
    else:
        s.status = "OPEN"
        return
    req = approvals.create(db, actor, "CASH_DIFFERENCE", "cashier_session_opening", s.id,
                           f"Opening float of session {s.session_number}", why,
                           amount=abs(diff) if diff is not None else s.opening_amount, currency=s.currency,
                           exclude=[s.cashier_id, s.opening_confirmed_by],
                           payload={"opening": str(s.opening_amount), "expected": str(expected) if expected is not None else None,
                                    "difference": str(diff) if diff is not None else None, "source": s.opening_source})
    s.opening_approval_request_id = req.id
    s.status = "PENDING_OPENING"


def confirm_opening(db: Session, actor: Actor, session_id: uuid.UUID, counted: Decimal) -> CashierSession:
    """Second-user confirmation of the opening float (FR-CSH-001: confirmed by a second user if configured)."""
    s = db.execute(select(CashierSession).where(CashierSession.id == session_id).with_for_update()).scalar_one_or_none()
    if s is None or s.branch_id not in actor.branch_ids:
        raise not_found("Cashier session")
    if s.status != "PENDING_OPENING" or s.opening_confirmed_by is not None or s.opening_approval_request_id is not None:
        raise invalid_state("This session is not waiting for opening confirmation")
    if s.cashier_id == actor.user_id:
        raise ApiError(403, "SELF_APPROVAL_NOT_ALLOWED", "The opening float must be confirmed by a different user",
                       rule_id="FR-CSH-001")
    counted = round_money(counted, s.currency)
    if counted != s.opening_amount:
        audit(db, actor, "cash.session.opening_mismatch", entity_type="cashier_session", entity_id=s.id,
              after={"cashier_count": s.opening_amount, "confirmer_count": counted}, outcome="FAILED")
        raise rule("FR-CSH-001", f"Your count {counted} does not match the cashier's count {s.opening_amount}. Recount "
                                 "together; the cashier can cancel and reopen with the agreed amount.")
    s.opening_confirmed_by, s.opening_confirmed_at = actor.user_id, datetime.now(timezone.utc)
    s.opening_confirmed_amount = counted
    _evaluate_opening(db, actor, s)
    audit(db, actor, "cash.session.opening_confirm", entity_type="cashier_session", entity_id=s.id,
          after={"counted": counted, "status": s.status}, amount=counted)
    return s


def cancel_opening(db: Session, actor: Actor, session_id: uuid.UUID, reason: str) -> CashierSession:
    s = db.execute(select(CashierSession).where(CashierSession.id == session_id).with_for_update()).scalar_one_or_none()
    if s is None or s.branch_id not in actor.branch_ids:
        raise not_found("Cashier session")
    if s.cashier_id != actor.user_id:
        raise ApiError(403, "PERMISSION_DENIED", "Only the session's cashier can cancel its opening")
    if s.status != "PENDING_OPENING":
        raise invalid_state("Only a session that has not opened yet can be cancelled")
    if s.opening_approval_request_id:
        from app.models.auth import ApprovalRequest
        approvals.cancel_system(db, actor, db.get(ApprovalRequest, s.opening_approval_request_id), reason)
    s.status, s.closed_at = "CANCELLED", datetime.now(timezone.utc)
    audit(db, actor, "cash.session.opening_cancel", entity_type="cashier_session", entity_id=s.id, reason=reason)
    return s


def _exec_opening_difference(db: Session, actor: Actor, req) -> dict:
    s = db.execute(select(CashierSession).where(CashierSession.id == req.entity_id).with_for_update()).scalar_one()
    if s.status != "PENDING_OPENING":
        raise invalid_state("Session is not awaiting approval of its opening float")
    other = db.execute(select(CashierSession.id).where(
        CashierSession.id != s.id, CashierSession.status.in_(OPEN_STATES),
        (CashierSession.cashier_id == s.cashier_id) | (CashierSession.drawer_id == s.drawer_id))).first()
    if other:
        raise invalid_state("The cashier or drawer now has another open session; reject this opening")
    s.status = "OPEN"
    audit(db, actor, "cash.session.opening_approve", entity_type="cashier_session", entity_id=s.id, approval_request_id=req.id)
    return {"session_status": s.status}


def _reject_opening_difference(db: Session, actor: Actor, req) -> dict:
    s = db.execute(select(CashierSession).where(CashierSession.id == req.entity_id).with_for_update()).scalar_one()
    if s.status == "PENDING_OPENING":
        s.status, s.closed_at = "CANCELLED", datetime.now(timezone.utc)   # cashier recounts and opens again
    return {"session_status": s.status}


def summary(db: Session, s: CashierSession) -> dict:
    rows = db.execute(select(CashMovement.direction, CashMovement.purpose, func.sum(CashMovement.amount), func.count())
                      .where(CashMovement.session_id == s.id).group_by(CashMovement.direction, CashMovement.purpose)).all()
    by = {f"{d}:{p}": {"direction": d, "purpose": p, "amount": str(a), "count": n} for d, p, a, n in rows}
    cash_in = sum((Decimal(a) for d, p, a, n in rows if d == "IN" and p != "OVER_SHORT"), ZERO)
    cash_out = sum((Decimal(a) for d, p, a, n in rows if d == "OUT" and p != "OVER_SHORT"), ZERO)
    return {"opening": str(s.opening_amount), "cash_in": str(cash_in), "cash_out": str(cash_out),
            "expected": str(s.opening_amount + cash_in - cash_out), "by_purpose": list(by.values())}


def close_session(db: Session, actor: Actor, session_id: uuid.UUID, counted: Decimal, denominations: dict | None,
                  explanation: str | None) -> CashierSession:
    s = db.execute(select(CashierSession).where(CashierSession.id == session_id).with_for_update()).scalar_one_or_none()
    if s is None or s.branch_id not in actor.branch_ids:
        raise not_found("Cashier session")
    if s.cashier_id != actor.user_id:
        raise ApiError(403, "PERMISSION_DENIED", "Only the session's cashier can close it")
    if s.status not in OPEN_STATES:
        raise invalid_state("Session is not open")
    pending = db.execute(select(CashTransfer.id).where(
        CashTransfer.status.in_(("PENDING", "PENDING_APPROVAL")),
        (CashTransfer.from_session_id == s.id) | (CashTransfer.to_session_id == s.id))).first()
    if pending:
        raise ApiError(409, "INVALID_STATE", "Confirm or cancel pending cash transfers before closing")
    if counted < 0:
        raise ApiError(422, "VALIDATION_ERROR", "Counted amount must not be negative")
    counted = round_money(counted, s.currency)
    if denominations:
        total = sum(to_decimal(k) * int(v) for k, v in denominations.items())
        if total != counted:
            raise ApiError(422, "VALIDATION_ERROR", f"Denomination total {total} does not equal counted amount {counted}")
    expected = expected_balance(db, s.id)
    diff = counted - expected
    tol = settings_svc.per_currency(db, "cash.difference_tolerance", s.currency)
    tol = tol if tol is not None else ZERO   # unconfigured → every non-zero difference requires approval
    seq = (db.execute(select(func.max(CashReconciliation.sequence)).where(CashReconciliation.session_id == s.id)).scalar() or 0) + 1
    rec = CashReconciliation(session_id=s.id, sequence=seq, expected_amount=expected, counted_amount=counted,
                             denominations=denominations, explanation=explanation, tolerance=tol, reconciled_by=actor.user_id,
                             status="WITHIN_TOLERANCE")
    db.add(rec)
    db.flush()
    if abs(diff) > tol:
        if not explanation or len(explanation.strip()) < 3:
            raise ApiError(422, "VALIDATION_ERROR", "An explanation is required for a difference above tolerance",
                           errors=[{"field": "explanation", "message": "Required"}])
        rec.status = "PENDING_APPROVAL"
        s.status = "PENDING_APPROVAL"
        req = approvals.create(db, actor, "CASH_DIFFERENCE", "cashier_session", s.id,
                               f"Cash difference {diff:+} on session {s.session_number}", explanation,
                               amount=abs(diff), currency=s.currency,
                               payload={"expected": str(expected), "counted": str(counted), "difference": str(diff),
                                        "reconciliation_id": str(rec.id)})
        rec.approval_request_id = req.id
        notifications.notify_permission(db, s.branch_id, "cash.difference.approve", "CASH_DISCREPANCY",
                                        f"Cash difference {diff:+} {s.currency} on {s.session_number}", explanation,
                                        link=f"/approvals/{req.id}", severity="WARNING", dedupe_key=f"cashdiff:{rec.id}",
                                        exclude=[actor.user_id])
    else:
        _finalise_close(db, actor, s, rec, diff)
    audit(db, actor, "cash.session.close", entity_type="cashier_session", entity_id=s.id,
          after={"expected": expected, "counted": counted, "difference": diff, "status": s.status}, amount=counted,
          reason=explanation)
    return s


def _finalise_close(db: Session, actor: Actor, s: CashierSession, rec: CashReconciliation, diff: Decimal):
    if diff != 0:
        db.add(CashMovement(session_id=s.id, direction="IN" if diff > 0 else "OUT", purpose="OVER_SHORT",
                            amount=abs(diff), currency=s.currency, source_type="RECONCILIATION", source_id=rec.id,
                            business_date=actor.business_date, user_id=actor.user_id))
    s.status, s.closed_at = "CLOSED", datetime.now(timezone.utc)


def _exec_difference(db: Session, actor: Actor, req) -> dict:
    s = db.execute(select(CashierSession).where(CashierSession.id == req.entity_id).with_for_update()).scalar_one()
    rec = db.get(CashReconciliation, uuid.UUID(req.payload["reconciliation_id"]))
    if s.status != "PENDING_APPROVAL":
        raise invalid_state("Session is not awaiting difference approval")
    rec.status = "APPROVED"
    _finalise_close(db, actor, s, rec, rec.counted_amount - rec.expected_amount)
    audit(db, actor, "cash.difference.approve", entity_type="cashier_session", entity_id=s.id, approval_request_id=req.id)
    return {"session_status": s.status}


def _reject_difference(db: Session, actor: Actor, req) -> dict:
    s = db.execute(select(CashierSession).where(CashierSession.id == req.entity_id).with_for_update()).scalar_one()
    rec = db.get(CashReconciliation, uuid.UUID(req.payload["reconciliation_id"]))
    rec.status = "REJECTED"
    s.status = "OPEN"   # cashier recounts; a new reconciliation is recorded on the next close
    return {"session_status": s.status}


def request_reopen(db: Session, actor: Actor, session_id: uuid.UUID, reason: str):
    s = db.get(CashierSession, session_id)
    if s is None or s.branch_id not in actor.branch_ids:
        raise not_found("Cashier session")
    if s.status != "CLOSED":
        raise invalid_state("Only closed sessions can be reopened")
    if db.execute(select(CashierSession.id).where(CashierSession.cashier_id == s.cashier_id,
                                                  CashierSession.status.in_(LIVE_STATES))).first():
        raise invalid_state("The cashier already has an open or pending session")
    return approvals.create(db, actor, "SESSION_REOPEN", "cashier_session", s.id, f"Reopen session {s.session_number}",
                            reason, payload={"requires_owner": True, "requires_owner_rule": "BR-CSH-004"})


def _exec_reopen(db: Session, actor: Actor, req) -> dict:
    s = db.execute(select(CashierSession).where(CashierSession.id == req.entity_id).with_for_update()).scalar_one()
    if s.status != "CLOSED":
        raise invalid_state("Session is not closed")
    s.status, s.reopen_count, s.closed_at = "REOPENED", s.reopen_count + 1, None
    audit(db, actor, "cash.session.reopen", entity_type="cashier_session", entity_id=s.id, approval_request_id=req.id)
    return {"session_status": s.status}


# ------------------------------------------------------------------------------------------------ transfers


def request_transfer(db: Session, actor: Actor, from_type: str, to_type: str, amount: Decimal, currency: str,
                     from_session_id: uuid.UUID | None, to_session_id: uuid.UUID | None, reference: str | None,
                     notes: str | None) -> CashTransfer:
    if from_type == to_type and from_type != "SESSION":
        raise ApiError(422, "VALIDATION_ERROR", "Source and destination must differ")
    if "SESSION" not in (from_type, to_type) and not actor.can("cash.view"):
        raise ApiError(422, "VALIDATION_ERROR", "Vault-to-bank transfers are recorded by managers")
    amount = round_money(amount, currency)
    if amount <= 0:
        raise ApiError(422, "VALIDATION_ERROR", "Amount must be positive")
    if from_type == "SESSION":
        src = open_session_for(db, actor, from_session_id, currency)
        if amount > expected_balance(db, src.id):
            raise ApiError(422, "INSUFFICIENT_CASH", "Transfer exceeds the drawer's expected balance")
        from_session_id = src.id
    if to_type == "SESSION":
        dst = db.get(CashierSession, to_session_id) if to_session_id else None
        if dst is None or dst.status not in OPEN_STATES or dst.currency != currency:
            raise ApiError(422, "VALIDATION_ERROR", "Destination session must be open and in the same currency")
        if from_session_id and dst.id == from_session_id:
            raise ApiError(422, "VALIDATION_ERROR", "Source and destination sessions must differ")
    if from_type == "BANK" or to_type == "BANK":
        if not reference:
            raise ApiError(422, "VALIDATION_ERROR", "A bank reference is required")
    threshold = settings_svc.per_currency(db, "cash.transfer_threshold", currency)
    needs_approval = threshold is None or amount > threshold
    t = CashTransfer(branch_id=actor.branch_id, transfer_number=next_number(db, actor.branch_id, "transfer", actor.business_date),
                     from_type=from_type, from_session_id=from_session_id, to_type=to_type, to_session_id=to_session_id,
                     amount=amount, currency=currency, reference=reference, notes=notes, sent_by=actor.user_id,
                     status="PENDING_APPROVAL" if needs_approval else "PENDING")
    db.add(t)
    db.flush()
    if needs_approval:
        req = approvals.create(db, actor, "CASH_TRANSFER", "cash_transfer", t.id,
                               f"Cash transfer {t.transfer_number}: {from_type} → {to_type} {amount} {currency}",
                               notes or "Cash transfer", amount=amount, currency=currency)
        t.approval_request_id = req.id
    audit(db, actor, "cash.transfer.request", entity_type="cash_transfer", entity_id=t.id,
          after={"from": from_type, "to": to_type, "amount": amount, "status": t.status}, amount=amount)
    return t


def _exec_transfer(db: Session, actor: Actor, req) -> dict:
    t = db.execute(select(CashTransfer).where(CashTransfer.id == req.entity_id).with_for_update()).scalar_one()
    if t.status != "PENDING_APPROVAL":
        raise invalid_state("Transfer is not awaiting approval")
    t.status = "PENDING"
    return {"transfer_status": t.status}


def _reject_transfer(db: Session, actor: Actor, req) -> dict:
    t = db.get(CashTransfer, req.entity_id)
    if t and t.status == "PENDING_APPROVAL":
        t.status = "REJECTED"
    return {}


def confirm_transfer(db: Session, actor: Actor, transfer_id: uuid.UUID) -> CashTransfer:
    """BR-CSH-003: receiver (≠ sender) confirms; only then do movements post (FR-CSH-005 AC1)."""
    t = db.execute(select(CashTransfer).where(CashTransfer.id == transfer_id).with_for_update()).scalar_one_or_none()
    if t is None or t.branch_id not in actor.branch_ids:
        raise not_found("Cash transfer")
    if t.status != "PENDING":
        raise invalid_state(f"Transfer is {t.status.lower().replace('_', ' ')}")
    if t.sent_by == actor.user_id:
        raise ApiError(403, "SELF_APPROVAL_NOT_ALLOWED", "The receiver must be a different user from the sender",
                       rule_id="BR-CSH-003")
    if t.to_type == "SESSION":
        dst = db.execute(select(CashierSession).where(CashierSession.id == t.to_session_id).with_for_update()).scalar_one()
        if dst.cashier_id != actor.user_id:
            raise ApiError(403, "PERMISSION_DENIED", "Only the receiving session's cashier can confirm")
    if t.from_session_id:
        src = db.execute(select(CashierSession).where(CashierSession.id == t.from_session_id).with_for_update()).scalar_one()
        add_movement(db, actor, src, "OUT", "TRANSFER_OUT", t.amount, "CASH_TRANSFER", t.id, reference=t.transfer_number)
    if t.to_type == "SESSION":
        add_movement(db, actor, dst, "IN", "TRANSFER_IN", t.amount, "CASH_TRANSFER", t.id, reference=t.transfer_number)
    t.status, t.received_by, t.confirmed_at = "CONFIRMED", actor.user_id, datetime.now(timezone.utc)
    audit(db, actor, "cash.transfer.confirm", entity_type="cash_transfer", entity_id=t.id, amount=t.amount)
    return t


def cancel_transfer(db: Session, actor: Actor, transfer_id: uuid.UUID, reason: str) -> CashTransfer:
    t = db.execute(select(CashTransfer).where(CashTransfer.id == transfer_id).with_for_update()).scalar_one_or_none()
    if t is None or t.branch_id not in actor.branch_ids:
        raise not_found("Cash transfer")
    if t.status not in ("PENDING", "PENDING_APPROVAL"):
        raise invalid_state("Only pending transfers can be cancelled")
    if t.sent_by != actor.user_id and not actor.can("cash.transfer.approve"):
        raise ApiError(403, "PERMISSION_DENIED", "Only the sender or an approver can cancel")
    t.status = "CANCELLED"
    if t.approval_request_id:
        from app.models.auth import ApprovalRequest
        approvals.cancel_system(db, actor, db.get(ApprovalRequest, t.approval_request_id), reason)
    audit(db, actor, "cash.transfer.cancel", entity_type="cash_transfer", entity_id=t.id, reason=reason)
    return t


approvals.register("CASH_DIFFERENCE", _exec_difference, _reject_difference, link=lambda r: f"/cashier/sessions/{r.entity_id}")
approvals.register("CASH_DIFFERENCE:cashier_session_opening", _exec_opening_difference, _reject_opening_difference,
                   link=lambda r: f"/cashier/sessions/{r.entity_id}")
approvals.register("SESSION_REOPEN", _exec_reopen, link=lambda r: f"/cashier/sessions/{r.entity_id}")
approvals.register("CASH_TRANSFER", _exec_transfer, _reject_transfer, link=lambda r: "/cashier/transfers")
