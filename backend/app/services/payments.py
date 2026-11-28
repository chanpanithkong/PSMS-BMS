"""Repayments, allocation, receipts, reversals, refunds, fee waivers (FR-PAY-001…012, FR-CALC-008/012,
BR-PAY-001…005, BR-REV-001…003)."""
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.calc import engine as E
from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError, invalid_state, not_found, rule
from app.core.money import ZERO, quantum, round_money
from app.core.numbering import next_number
from app.models.auth import ApprovalRequest
from app.models.cash import CashierSession, CashMovement
from app.models.contracts import (ContractRenewal, ForfeitureReview, ItemRelease, LoanCharge, PawnContract, Payment,
                                  PaymentAllocation, PaymentReversal, Refund)
from app.services import approvals, cash, contracts as contracts_svc, items as items_svc, jobs, ledger, notifications
from app.services import settings as settings_svc

PURPOSE = {"PRINCIPAL": "REPAYMENT_PRINCIPAL", "INTEREST": "REPAYMENT_INTEREST", "FEE": "REPAYMENT_FEE",
           "OVERDUE": "REPAYMENT_OVERDUE", "CREDIT": "CUSTOMER_CREDIT"}


def check_method(db: Session, method: str, reference: str | None) -> None:
    allowed = settings_svc.get(db, "payment.methods") or ["CASH"]
    if method not in allowed:
        raise rule("FR-PAY-004", f"Payment method {method} is not accepted (configured: {', '.join(allowed)})")
    if method != "CASH" and not (reference and reference.strip()):
        raise ApiError(422, "VALIDATION_ERROR", "A reference is required for non-cash payments", rule_id="FR-PAY-004",
                       errors=[{"field": "reference", "message": "Required for non-cash payments"}])


def check_duplicate(db: Session, c: PawnContract, amount: Decimal, method: str, reference: str | None,
                    confirmation: str | None) -> None:
    """FR-PAY-007: same contract, amount and non-cash reference within the configured window."""
    if method == "CASH" or not reference:
        return
    window = int(settings_svc.get(db, "payment.duplicate_window_minutes", 1440))
    since = datetime.now(timezone.utc) - timedelta(minutes=window)
    dup = db.execute(select(Payment.receipt_number).where(
        Payment.contract_id == c.id, Payment.amount == amount, Payment.external_reference == reference.strip(),
        Payment.status == "POSTED", Payment.received_at >= since)).scalars().first()
    dup_ref = db.execute(select(Payment.receipt_number).where(
        Payment.method == method, Payment.external_reference == reference.strip(), Payment.status == "POSTED",
        Payment.received_at >= since)).scalars().first()
    if (dup or dup_ref) and not (confirmation and confirmation.strip()):
        raise ApiError(409, "POSSIBLE_DUPLICATE", f"A payment with reference {reference} was already posted ({dup or dup_ref})",
                       rule_id="BR-PAY-005", extra={"receipt_number": dup or dup_ref})


def _cancel_forfeiture_review(db: Session, actor: Actor, c: PawnContract) -> bool:
    """BR-FOR-003: a payment received after forfeiture review starts but before approval cancels the review."""
    if c.status != "FORFEITURE_REVIEW":
        return False
    rev = db.execute(select(ForfeitureReview).where(ForfeitureReview.contract_id == c.id,
                                                    ForfeitureReview.status == "OPEN").with_for_update()).scalar_one_or_none()
    if rev:
        rev.status, rev.decided_at = "CANCELLED_BY_PAYMENT", datetime.now(timezone.utc)
        if rev.approval_request_id:
            approvals.cancel_system(db, actor, db.get(ApprovalRequest, rev.approval_request_id),
                                    "Cancelled by customer payment (BR-FOR-003)")
    c.status = "ACTIVE"
    audit(db, actor, "forfeiture.cancel_by_payment", entity_type="contract", entity_id=c.id, contract_id=c.id)
    return True


def _cash_movements(db: Session, actor: Actor, session, payment: Payment, allocations: dict, c: PawnContract):
    for comp, amt in allocations.items():
        if comp == "CASH_ROUNDING":
            if amt > 0:
                cash.add_movement(db, actor, session, "IN", "CASH_ROUNDING", amt, "PAYMENT", payment.id, c.id, payment.receipt_number)
            elif amt < 0:
                cash.add_movement(db, actor, session, "OUT", "CASH_ROUNDING", -amt, "PAYMENT", payment.id, c.id,
                                  payment.receipt_number, check_cash=False)
        elif amt > 0:
            cash.add_movement(db, actor, session, "IN", PURPOSE[comp], amt, "PAYMENT", payment.id, c.id, payment.receipt_number)


def post_payment(db: Session, actor: Actor, contract_id: uuid.UUID, amount: Decimal, currency: str, method: str,
                 reference: str | None, session_id: uuid.UUID | None, idempotency_key: str,
                 payment_type: str = "REPAYMENT", expected_payoff: Decimal | None = None,
                 duplicate_confirmation_reason: str | None = None) -> dict:
    c = contracts_svc.get(db, actor, contract_id, lock=True)       # lock order: contract → session → numbering
    if c.status not in ("ACTIVE", "FORFEITURE_REVIEW"):
        raise invalid_state(f"Payments cannot be posted to a contract in status {c.status}")
    if currency != c.currency:
        raise rule("BR-PAY-003", f"Payment currency must be the contract currency {c.currency}")
    if amount <= 0:
        raise rule("BR-PAY-003", "Payment amount must be positive")
    if amount != round_money(amount, c.currency):
        raise ApiError(422, "VALIDATION_ERROR", f"Amount has more decimals than {c.currency} allows")
    check_method(db, method, reference)
    check_duplicate(db, c, amount, method, reference, duplicate_confirmation_reason)
    session = cash.open_session_for(db, actor, session_id, c.currency) if method == "CASH" else None
    as_of = actor.business_date
    last = contracts_svc.last_posting_date(db, c)
    if last and as_of < last:
        raise invalid_state("Business date is before the last posting on this contract")
    terms = ledger.current_terms(db, c)
    et, st = ledger.engine_terms(terms), ledger.state(db, c, terms)
    try:
        plan = E.plan_payment(et, st, as_of, amount, cash=(method == "CASH"))
    except E.CalculationError as exc:
        raise rule(exc.rule_id or "FR-PAY-002", str(exc))
    if expected_payoff is not None and expected_payoff != plan.payoff_before.quantize(quantum(c.currency)):
        raise ApiError(409, "INVALID_STATE", "The payoff has changed since the quote; review the new quote",
                       rule_id="FR-CALC-010", extra={"payoff": str(plan.payoff_before.quantize(quantum(c.currency)))})
    if payment_type == "REDEMPTION":
        payable = plan.quote.cash_payable if method == "CASH" else plan.quote.payoff
        if amount != payable.quantize(quantum(c.currency)):
            raise rule("FR-PAY-001", f"Redemption amount must equal the payoff {payable.quantize(quantum(c.currency))}",
                       payoff=str(payable.quantize(quantum(c.currency))))
    status_before = c.status
    review_cancelled = _cancel_forfeiture_review(db, actor, c)
    p = Payment(branch_id=c.branch_id, receipt_number=next_number(db, c.branch_id, "receipt", as_of), contract_id=c.id,
                payment_type=payment_type if plan.is_full or payment_type != "REDEMPTION" else "REPAYMENT",
                amount=amount, cash_rounding=plan.cash_rounding, currency=c.currency, method=method,
                external_reference=reference.strip() if reference else None, business_date=as_of,
                cashier_session_id=session.id if session else None, idempotency_key=idempotency_key, terms_id=terms.id,
                interest_paid_to_before=c.interest_paid_to, overdue_charged_to_before=c.overdue_charged_to,
                status_before=status_before, recorded_by=actor.user_id,
                duplicate_confirmation_reason=duplicate_confirmation_reason,
                interest_paid_to_after=plan.interest_paid_to,
                overdue_charged_to_after=plan.overdue_charged_to if plan.quote.overdue.amount > 0 else c.overdue_charged_to,
                balances_after={k: str(v) for k, v in plan.balances_after.items()})
    if plan.is_full and payment_type == "REPAYMENT":
        p.payment_type = "REDEMPTION"
    db.add(p)
    db.flush()
    for ch in plan.charges:
        ledger.post_charge(db, c, terms.id, ch.component, ch.amount, as_of, "PAYMENT", p.id, actor.user_id,
                           period_from=ch.period_from, period_to=ch.period_to, fee_code=ch.fee_code, detail=ch.detail)
    for comp, amt in plan.allocations.items():
        if amt != 0:
            db.add(PaymentAllocation(payment_id=p.id, contract_id=c.id, component=comp, amount=amt,
                                     period_from=plan.quote.interest.period_from if comp == "INTEREST" else None,
                                     period_to=plan.quote.interest.period_to if comp == "INTEREST" else None))
    c.interest_paid_to, c.overdue_charged_to = p.interest_paid_to_after, p.overdue_charged_to_after
    db.flush()
    if session is not None:
        _cash_movements(db, actor, session, p, plan.allocations, c)
    remaining = ledger.outstanding_total(ledger.state(db, c, terms))
    if remaining < 0:
        raise ApiError(500, "INTERNAL_ERROR", "Allocation produced a negative balance")
    if remaining == 0:
        c.status, c.redemption_payment_id = "REDEMPTION_PAID", p.id
        for ci, it in contracts_svc.contract_items(db, c.id):
            if ci.active and it.status == "IN_CUSTODY":
                items_svc.transition(db.execute(select(type(it)).where(type(it).id == it.id).with_for_update()).scalar_one(),
                                     "RELEASE_PENDING")
        notifications.notify_permission(db, c.branch_id, "item.release", "RELEASE_TASK",
                                        f"Release items for {c.contract_number}", "Redemption paid; verify and release",
                                        link=f"/redemption/release?contract={c.id}", dedupe_key=f"release:{c.id}:{p.id}")
    c.row_version += 1
    jobs.enqueue(db, "documents.payment", {"payment_id": str(p.id), "user_id": str(actor.user_id)}, f"docs:payment:{p.id}")
    audit(db, actor, "payment.post", entity_type="payment", entity_id=p.id, contract_id=c.id, amount=amount,
          after={"receipt_number": p.receipt_number, "type": p.payment_type, "method": method,
                 "allocations": {k: str(v) for k, v in plan.allocations.items()}, "interest_paid_to": c.interest_paid_to,
                 "contract_status": c.status, "forfeiture_review_cancelled": review_cancelled},
          reason=duplicate_confirmation_reason)
    return serialize(db, p)


def serialize(db: Session, p: Payment) -> dict:
    allocs = db.execute(select(PaymentAllocation).where(PaymentAllocation.payment_id == p.id)).scalars().all()
    c = db.get(PawnContract, p.contract_id)
    rev = db.execute(select(PaymentReversal).where(PaymentReversal.payment_id == p.id)).scalar_one_or_none()
    pending = db.execute(select(ApprovalRequest.id).where(ApprovalRequest.entity_type == "payment",
                                                          ApprovalRequest.entity_id == p.id,
                                                          ApprovalRequest.status == "PENDING")).scalar_one_or_none()
    from app.models.auth import User
    from app.models.customers import Customer
    cust = db.get(Customer, c.customer_id)
    return {
        "payment_id": str(p.id), "id": str(p.id), "receipt_number": p.receipt_number, "contract_id": str(c.id),
        "contract_number": c.contract_number, "ticket_number": c.ticket_number,
        "customer": {"id": str(cust.id), "full_name_en": cust.full_name_en, "customer_number": cust.customer_number},
        "payment_type": p.payment_type, "business_date": p.business_date.isoformat(), "amount": str(p.amount),
        "currency": p.currency, "method": p.method, "reference": p.external_reference,
        "cash_rounding": str(p.cash_rounding), "status": p.status, "received_at": p.received_at.isoformat() if p.received_at else None,
        "allocations": [{"component": a.component, "amount": str(a.amount), "status": a.status,
                         "period_from": a.period_from.isoformat() if a.period_from else None,
                         "period_to": a.period_to.isoformat() if a.period_to else None} for a in allocs],
        "balances_after": p.balances_after, "interest_paid_to": p.interest_paid_to_after.isoformat() if p.interest_paid_to_after else None,
        "terms_version": None, "contract_status": c.status, "cashier": (db.get(User, p.recorded_by).display_name),
        "reversal": {"reversed_at": rev.reversed_at.isoformat(), "reason": rev.reason} if rev else None,
        "reversal_pending": bool(pending),
    }


# ------------------------------------------------------------------------------------------------ reversals


def _guard_amendment(db: Session, p: Payment) -> None:
    """A term amendment settled interest from this payment's date; reversing it would re-accrue that period twice
    and at the amended rate (FR-CALC-012)."""
    from app.services import amendments
    if amendments.applied_after(db, p.contract_id, p.created_at) is not None:
        raise invalid_state("A contract amendment was applied after this payment, so it cannot be reversed. "
                            "Record an approved adjustment instead (FR-PAY-010).")


def request_reversal(db: Session, actor: Actor, payment_id: uuid.UUID, reason: str, incident_note: str | None):
    p = db.execute(select(Payment).where(Payment.id == payment_id).with_for_update()).scalar_one_or_none()
    if p is None or p.branch_id not in actor.branch_ids:
        raise not_found("Payment")
    if p.status != "POSTED" or p.payment_type == "ORIGINATION_DEDUCTION":
        raise invalid_state("Only posted repayments, renewals and redemptions can be reversed")
    later = db.execute(select(Payment.receipt_number).where(Payment.contract_id == p.contract_id, Payment.status == "POSTED",
                                                            Payment.created_at > p.created_at)).scalars().first()
    if later:
        raise invalid_state(f"Reverse later payment {later} first (payments are reversed in reverse posting order)")
    c = db.get(PawnContract, p.contract_id)
    if c.status in ("FORFEITED", "CANCELLED"):
        raise invalid_state(f"Contract is {c.status}")
    _guard_amendment(db, p)
    released = c.status == "REDEEMED"
    if released and not (incident_note and incident_note.strip()):
        raise rule("BR-REV-002", "Reversal after item release requires an incident note and OWNER approval")
    return approvals.create(db, actor, "PAYMENT_REVERSAL", "payment", p.id,
                            f"Reverse {p.payment_type.lower()} {p.receipt_number} ({p.amount} {p.currency})", reason,
                            amount=p.amount, currency=p.currency, exclude=[p.recorded_by],
                            payload={"receipt_number": p.receipt_number, "contract_id": str(c.id),
                                     "requires_owner": released, "requires_owner_rule": "BR-REV-002",
                                     "incident_note": incident_note})


def _exec_reversal(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    p = db.execute(select(Payment).where(Payment.id == req.entity_id).with_for_update()).scalar_one()
    c = db.execute(select(PawnContract).where(PawnContract.id == p.contract_id).with_for_update()).scalar_one()
    if p.status != "POSTED":
        raise invalid_state("Payment already reversed")
    _guard_amendment(db, p)
    later = db.execute(select(Payment.id).where(Payment.contract_id == c.id, Payment.status == "POSTED",
                                                Payment.created_at > p.created_at)).first()
    if later:
        raise invalid_state("A later payment exists; reverse it first")
    now = datetime.now(timezone.utc)
    p.status = "REVERSED"
    # the reversal row is immutable once inserted, so it is added last with its cash/refund links
    rev = PaymentReversal(id=uuid.uuid4(), payment_id=p.id, reason=req.reason, approval_request_id=req.id,
                          business_date=actor.business_date, reversed_by=actor.user_id)
    for a in db.execute(select(PaymentAllocation).where(PaymentAllocation.payment_id == p.id,
                                                        PaymentAllocation.status == "ACTIVE")).scalars():
        a.status, a.cancelled_by_reversal_id = "CANCELLED", rev.id
    for ch in db.execute(select(LoanCharge).where(LoanCharge.source_id == p.id, LoanCharge.status == "ACTIVE")).scalars():
        ch.status = "REVERSED"
    if p.payment_type == "RENEWAL":
        ren = db.execute(select(ContractRenewal).where(ContractRenewal.payment_id == p.id)).scalar_one()
        for ch in db.execute(select(LoanCharge).where(LoanCharge.source_type == "RENEWAL", LoanCharge.source_id == ren.id,
                                                      LoanCharge.status == "ACTIVE")).scalars():
            ch.status = "REVERSED"
        from app.models.contracts import ContractTerms
        prev = db.get(ContractTerms, ren.previous_terms_id)
        c.current_terms_id, c.maturity_date, c.grace_end_date = prev.id, prev.maturity_date, prev.grace_end_date
        c.renewal_count -= 1
        c.ticket_number = ren.ticket_number.rsplit("-R", 1)[0] + (f"-R{c.renewal_count}" if c.renewal_count else "")
        ren.reversed_at = now
    # FR-CALC-012: interest accrues again from the last valid settlement date
    c.interest_paid_to, c.overdue_charged_to = p.interest_paid_to_before, p.overdue_charged_to_before
    if c.status == "REDEMPTION_PAID":
        c.status = "ACTIVE"
        c.redemption_payment_id = None
        for ci, it in contracts_svc.contract_items(db, c.id):
            if ci.active and it.status == "RELEASE_PENDING":
                items_svc.transition(it, "IN_CUSTODY")
    elif c.status == "REDEEMED":
        c.status = "ACTIVE"    # items remain RELEASED; flagged for owner follow-up via incident note
    result = {"contract_status": c.status, "interest_paid_to": c.interest_paid_to.isoformat() if c.interest_paid_to else None}
    session = db.get(CashierSession, p.cashier_session_id) if p.cashier_session_id else None
    if session is not None and session.status in cash.OPEN_STATES and p.method == "CASH":
        m = CashMovement(session_id=session.id, direction="OUT", purpose="REVERSAL", amount=p.amount, currency=p.currency,
                         source_type="PAYMENT_REVERSAL", source_id=rev.id, contract_id=c.id, reference=p.receipt_number,
                         business_date=actor.business_date, user_id=actor.user_id)
        db.add(m)
        db.flush()
        rev.cash_movement_id = m.id
        result["cash"] = "compensating movement in original session"
    else:
        r = Refund(branch_id=c.branch_id, refund_number=next_number(db, c.branch_id, "refund", actor.business_date),
                   contract_id=c.id, customer_id=c.customer_id, amount=p.amount, currency=p.currency, source="REVERSAL",
                   source_payment_id=p.id, reason=f"Reversal of {p.receipt_number}: {req.reason}", status="LIABILITY",
                   requested_by=req.requested_by)
        db.add(r)
        db.flush()
        rev.refund_id = r.id
        result["refund_liability"] = r.refund_number
    db.add(rev)
    db.flush()
    c.row_version += 1
    jobs.enqueue(db, "documents.payment", {"payment_id": str(p.id), "user_id": str(actor.user_id), "reprint": True},
                 f"docs:payment-cancelled:{p.id}")
    audit(db, actor, "payment.reverse", entity_type="payment", entity_id=p.id, contract_id=c.id, amount=p.amount,
          approval_request_id=req.id, after=result, reason=req.reason)
    return result


# ------------------------------------------------------------------------------------------------ refunds


def refundable(db: Session, c: PawnContract) -> dict:
    liabilities = db.execute(select(Refund).where(Refund.contract_id == c.id, Refund.status == "LIABILITY")).scalars().all()
    return {"credit": ledger.credit_available(db, c.id), "liabilities": liabilities}


def request_refund(db: Session, actor: Actor, contract_id: uuid.UUID, amount: Decimal, method: str, reason: str,
                   liability_id: uuid.UUID | None) -> Refund:
    c = contracts_svc.get(db, actor, contract_id, lock=True)
    check_method(db, method, "pending" if method != "CASH" else None)
    if liability_id:
        r = db.execute(select(Refund).where(Refund.id == liability_id, Refund.contract_id == c.id).with_for_update()).scalar_one_or_none()
        if r is None or r.status != "LIABILITY":
            raise invalid_state("Refund liability not found or already requested")
        if amount != r.amount:
            raise rule("BR-REV-003", f"Refund must equal the reversed amount {r.amount}")
        r.status, r.method, r.reason = "REQUESTED", method, f"{r.reason} | {reason}"
    else:
        avail = ledger.credit_available(db, c.id)
        if amount <= 0 or amount > avail:
            raise rule("BR-REV-003", f"Refund cannot exceed the customer credit available ({avail})")
        r = Refund(branch_id=c.branch_id, refund_number=next_number(db, c.branch_id, "refund", actor.business_date),
                   contract_id=c.id, customer_id=c.customer_id, amount=amount, currency=c.currency, source="CREDIT",
                   method=method, reason=reason, status="REQUESTED", requested_by=actor.user_id)
        db.add(r)
        db.flush()
    req = approvals.create(db, actor, "REFUND", "refund", r.id, f"Refund {r.refund_number}: {r.amount} {r.currency}", reason,
                           amount=r.amount, currency=r.currency, payload={"contract_id": str(c.id), "method": method})
    r.approval_request_id = req.id
    audit(db, actor, "refund.request", entity_type="refund", entity_id=r.id, contract_id=c.id, amount=r.amount, reason=reason)
    return r


def _exec_refund(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    r = db.execute(select(Refund).where(Refund.id == req.entity_id).with_for_update()).scalar_one()
    if r.status != "REQUESTED":
        raise invalid_state("Refund is not awaiting approval")
    r.status = "APPROVED"
    notifications.notify_permission(db, r.branch_id, "refund.complete", "SYSTEM", f"Refund {r.refund_number} approved for payout",
                                    link="/payments/refunds", dedupe_key=f"refund:{r.id}")
    return {"refund_status": r.status}


def _reject_refund(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    r = db.get(Refund, req.entity_id)
    if r and r.status == "REQUESTED":
        r.status = "LIABILITY" if r.source == "REVERSAL" else "REJECTED"
    return {}


def complete_refund(db: Session, actor: Actor, refund_id: uuid.UUID, method: str, session_id: uuid.UUID | None,
                    reference: str | None) -> Refund:
    r = db.execute(select(Refund).where(Refund.id == refund_id).with_for_update()).scalar_one_or_none()
    if r is None or r.branch_id not in actor.branch_ids:
        raise not_found("Refund")
    if r.status != "APPROVED":
        raise invalid_state("Refund is not approved")
    check_method(db, method, reference)
    if method == "CASH":
        s = cash.open_session_for(db, actor, session_id, r.currency)
        m = cash.add_movement(db, actor, s, "OUT", "REFUND", r.amount, "REFUND", r.id, r.contract_id, r.refund_number)
        r.cash_movement_id = m.id
    r.status, r.method, r.reference = "COMPLETED", method, reference
    r.completed_by, r.completed_at = actor.user_id, datetime.now(timezone.utc)
    jobs.enqueue(db, "documents.refund", {"refund_id": str(r.id), "user_id": str(actor.user_id)}, f"docs:refund:{r.id}")
    audit(db, actor, "refund.complete", entity_type="refund", entity_id=r.id, contract_id=r.contract_id, amount=r.amount,
          after={"method": method, "reference": reference})
    return r


# ------------------------------------------------------------------------------------------------ fee waivers


def request_waiver(db: Session, actor: Actor, contract_id: uuid.UUID, fee_code: str, amount: Decimal, reason: str):
    c = contracts_svc.get(db, actor, contract_id, lock=True)
    if c.status not in ("ACTIVE", "FORFEITURE_REVIEW"):
        raise invalid_state("Fee waivers apply to active contracts")
    terms = ledger.current_terms(db, c)
    fdef = next((f for f in terms.params.get("fees", []) if f["fee_code"] == fee_code), None)
    if fdef is None or not fdef.get("waivable"):
        raise rule("BR-FEE-001", f"Fee {fee_code} is not waivable under the contract terms")
    due = Decimal(db.execute(select(func.coalesce(func.sum(LoanCharge.amount), 0)).where(
        LoanCharge.contract_id == c.id, LoanCharge.fee_code == fee_code, LoanCharge.status == "ACTIVE",
        LoanCharge.component.in_(("FEE", "WAIVER")))).scalar())
    fees_due = ledger.component_sums(db, c.id)["FEE"]
    if amount <= 0 or amount > min(due, fees_due):
        raise rule("BR-FEE-001", f"Waiver must be positive and not exceed the unpaid fee ({min(due, fees_due)})")
    return approvals.create(db, actor, "FEE_WAIVER", "contract", c.id, f"Waive {amount} {c.currency} of fee {fee_code}",
                            reason, amount=amount, currency=c.currency, payload={"fee_code": fee_code, "amount": str(amount)})


def _exec_waiver(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    c = db.execute(select(PawnContract).where(PawnContract.id == req.entity_id).with_for_update()).scalar_one()
    amount = Decimal(req.payload["amount"])
    if amount > ledger.component_sums(db, c.id)["FEE"]:
        raise rule("BR-FEE-001", "Fee balance is now lower than the waiver amount")
    ledger.post_charge(db, c, c.current_terms_id, "WAIVER", -amount, actor.business_date, "WAIVER", req.id, actor.user_id,
                       fee_code=req.payload["fee_code"], detail={"approval_request_id": str(req.id)})
    audit(db, actor, "fee.waive", entity_type="contract", entity_id=c.id, contract_id=c.id, amount=amount,
          approval_request_id=req.id, reason=req.reason)
    return {"waived": str(amount)}


def list_query(actor: Actor, contract_id=None, date_from=None, date_to=None, method=None, status=None, cashier_id=None,
               payment_type=None, q=None):
    stmt = select(Payment).where(Payment.branch_id.in_(actor.branch_ids), Payment.payment_type != "ORIGINATION_DEDUCTION")
    if contract_id:
        stmt = stmt.where(Payment.contract_id == contract_id)
    if date_from:
        stmt = stmt.where(Payment.business_date >= date_from)
    if date_to:
        stmt = stmt.where(Payment.business_date <= date_to)
    if method:
        stmt = stmt.where(Payment.method == method)
    if status:
        stmt = stmt.where(Payment.status == status)
    if cashier_id:
        stmt = stmt.where(Payment.recorded_by == cashier_id)
    if payment_type:
        stmt = stmt.where(Payment.payment_type == payment_type)
    if q:
        stmt = stmt.where(Payment.receipt_number.ilike(f"%{q}%") | Payment.external_reference.ilike(f"%{q}%"))
    return stmt


approvals.register("PAYMENT_REVERSAL", _exec_reversal, link=lambda r: f"/payments/{r.entity_id}")
approvals.register("REFUND", _exec_refund, _reject_refund, link=lambda r: "/payments/refunds")
approvals.register("FEE_WAIVER", _exec_waiver, link=lambda r: f"/contracts/{r.entity_id}")
