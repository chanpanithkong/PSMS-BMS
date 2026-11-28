"""Petty-cash operating expenses (FR-CSH-006).

A cashier pays an approved expense category out of their own open session against a receipt reference (AC1). Up to
`expense.approval_threshold` it posts at once; above it (or when no threshold is set) a manager approves first and the
cash leaves the drawer only on approval. Expenses use the EXPENSE cash purpose, separate from loan and income
movements, and are reported separately (FIN-09, and after the operational result in FIN-08).
"""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError, invalid_state, not_found, rule
from app.core.money import round_money
from app.core.numbering import next_number
from app.models.cash import CashierSession, OperatingExpense
from app.services import approvals, cash
from app.services import settings as settings_svc


def categories(db: Session) -> list[dict]:
    return settings_svc.get(db, "expense.categories") or []


def record(db: Session, actor: Actor, session_id: uuid.UUID | None, category_code: str, amount: Decimal, currency: str,
           receipt_reference: str, description: str, payee: str | None) -> OperatingExpense:
    cats = {c["code"]: c for c in categories(db)}
    if not cats:
        raise rule("FR-CSH-006", "Expense categories have not been configured and approved")
    if category_code not in cats:
        raise ApiError(422, "VALIDATION_ERROR", f"Unknown expense category {category_code}",
                       errors=[{"field": "category_code", "message": "Choose a configured category"}])
    if not (receipt_reference and receipt_reference.strip()):
        raise rule("FR-CSH-006", "A receipt reference is required for every expense",
                   errors=[{"field": "receipt_reference", "message": "Required"}])
    session = cash.open_session_for(db, actor, session_id, currency)
    amount = round_money(amount, currency)
    if amount <= 0 or amount != Decimal(amount):
        raise ApiError(422, "VALIDATION_ERROR", "Amount must be positive")
    e = OperatingExpense(branch_id=session.branch_id, expense_number=next_number(db, session.branch_id, "expense", actor.business_date),
                         session_id=session.id, category_code=category_code, description=description.strip(),
                         payee=(payee or "").strip() or None, amount=amount, currency=currency,
                         receipt_reference=receipt_reference.strip(), business_date=actor.business_date,
                         status="PENDING_APPROVAL", recorded_by=actor.user_id)
    db.add(e)
    db.flush()
    threshold = settings_svc.per_currency(db, "expense.approval_threshold", currency)
    audit(db, actor, "expense.record", entity_type="operating_expense", entity_id=e.id, amount=amount,
          after={"number": e.expense_number, "category": category_code, "receipt": e.receipt_reference,
                 "threshold": str(threshold) if threshold is not None else None})
    if threshold is not None and amount <= threshold:
        _post(db, actor, e, session)
    else:
        req = approvals.create(db, actor, "EXPENSE", "operating_expense", e.id,
                               f"Expense {e.expense_number}: {cats[category_code]['name']} {amount} {currency}",
                               f"{e.description} (receipt {e.receipt_reference})", amount=amount, currency=currency,
                               payload={"category": category_code, "payee": e.payee, "receipt": e.receipt_reference,
                                        "session": session.session_number})
        e.approval_request_id = req.id
    return e


def _post(db: Session, actor: Actor, e: OperatingExpense, session: CashierSession) -> None:
    m = cash.add_movement(db, actor, session, "OUT", "EXPENSE", e.amount, "EXPENSE", e.id, reference=e.receipt_reference)
    e.cash_movement_id, e.status, e.posted_at = m.id, "POSTED", datetime.now(timezone.utc)
    audit(db, actor, "expense.post", entity_type="operating_expense", entity_id=e.id, amount=e.amount,
          after={"number": e.expense_number, "session": session.session_number})


def _exec(db: Session, actor: Actor, req) -> dict:
    e = db.execute(select(OperatingExpense).where(OperatingExpense.id == req.entity_id).with_for_update()).scalar_one()
    if e.status != "PENDING_APPROVAL":
        raise invalid_state(f"Expense is {e.status.lower()}")
    session = db.execute(select(CashierSession).where(CashierSession.id == e.session_id).with_for_update()).scalar_one()
    if session.status not in cash.OPEN_STATES:
        raise ApiError(409, "SESSION_NOT_OPEN", f"Session {session.session_number} has closed; reject this expense and "
                                                "record it again in an open session", rule_id="FR-CSH-006")
    _post(db, actor, e, session)
    return {"expense_status": e.status}


def _reject(db: Session, actor: Actor, req) -> dict:
    e = db.execute(select(OperatingExpense).where(OperatingExpense.id == req.entity_id).with_for_update()).scalar_one()
    if e.status == "PENDING_APPROVAL":
        e.status = "REJECTED" if req.status == "REJECTED" else "CANCELLED"
    return {"expense_status": e.status}


def cancel(db: Session, actor: Actor, expense_id: uuid.UUID, reason: str) -> OperatingExpense:
    e = db.execute(select(OperatingExpense).where(OperatingExpense.id == expense_id).with_for_update()).scalar_one_or_none()
    if e is None or e.branch_id not in actor.branch_ids:
        raise not_found("Expense")
    if e.recorded_by != actor.user_id:
        raise ApiError(403, "PERMISSION_DENIED", "Only the cashier who recorded the expense can cancel it")
    if e.status != "PENDING_APPROVAL":
        raise invalid_state("Only an expense awaiting approval can be cancelled; posted expenses stay in the cash record")
    from app.models.auth import ApprovalRequest
    approvals.cancel_system(db, actor, db.get(ApprovalRequest, e.approval_request_id), reason)
    e.status = "CANCELLED"
    audit(db, actor, "expense.cancel", entity_type="operating_expense", entity_id=e.id, reason=reason)
    return e


approvals.register("EXPENSE", _exec, _reject, link=lambda r: "/cashier/expenses")
