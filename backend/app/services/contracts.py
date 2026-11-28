"""Pawn contracts: creation, preview, approval, activation/disbursement, cancellation, quotes, timeline
(FR-CTR-001…013, FR-CALC-001/010, BR-ELG-001…003, BR-CUS-002/003, BR-ITM-001/003/004, BR-CTR-001…003)."""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.calc import engine as E
from app.core.audit import audit, snapshot
from app.core.context import Actor
from app.core.errors import ApiError, invalid_state, not_found, rule
from app.core.money import ZERO, quantum, round_money
from app.core.numbering import next_number
from app.models.auth import ApprovalRequest, User
from app.models.config import ItemCategory, LoanProduct
from app.models.contracts import (ContractItem, ContractRenewal, ContractTerms, CustomerNotice, LoanCharge,
                                  PawnContract, Payment, PaymentAllocation)
from app.models.customers import Customer
from app.models.items import PawnItem
from app.services import approvals, cash, customers as customers_svc, items as items_svc, jobs, ledger, notifications, products
from app.services import settings as settings_svc

ACTIVE_LIKE = ("ACTIVE", "FORFEITURE_REVIEW")
OPEN_STATUSES = ("DRAFT", "PENDING_APPROVAL", "APPROVED", "ACTIVE", "REDEMPTION_PAID", "FORFEITURE_REVIEW")


def get(db: Session, actor: Actor, contract_id: uuid.UUID, lock: bool = False) -> PawnContract:
    q = select(PawnContract).where(PawnContract.id == contract_id)
    if lock:
        q = q.with_for_update()
    c = db.execute(q).scalar_one_or_none()
    if c is None or c.branch_id not in actor.branch_ids:
        raise not_found("Contract")
    return c


def find(db: Session, actor: Actor, code: str) -> PawnContract | None:
    """Ticket (incl. renewal suffix), contract or draft number (FR-RED-001)."""
    code = code.strip().upper()
    base = code.split("-R")[0] if "-R" in code else code
    return db.execute(select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids), or_(
        PawnContract.ticket_number == code, PawnContract.contract_number == code, PawnContract.draft_number == code,
        func.split_part(PawnContract.ticket_number, "-R", 1) == base))).scalars().first()


def contract_items(db: Session, contract_id: uuid.UUID) -> list[tuple[ContractItem, PawnItem]]:
    return list(db.execute(select(ContractItem, PawnItem).join(PawnItem, PawnItem.id == ContractItem.item_id)
                           .where(ContractItem.contract_id == contract_id)).all())


# ------------------------------------------------------------------------------------------------ eligibility


def _active_product(db: Session, product_id: uuid.UUID) -> LoanProduct:
    p = db.get(LoanProduct, product_id)
    if p is None or p.status != "ACTIVE":
        raise rule("BR-INT-001", "Only an approved, active loan product can be used")
    return p


def eligibility(db: Session, actor: Actor, customer: Customer, items: list[PawnItem], product: LoanProduct,
                principal: Decimal, on: date, contract_id: uuid.UUID | None = None) -> dict:
    """Returns {"blocking": [...], "approval": [...], "activation": [...], "ltv": Decimal, "collateral": Decimal}."""
    blocking, approval, activation = [], [], []
    if customer.status == "BLOCKED":
        blocking.append({"rule_id": "BR-CUS-003", "message": f"Customer is blocked: {customer.status_reason or ''}".strip()})
    elif customer.status in ("INACTIVE", "DECEASED"):
        blocking.append({"rule_id": "BR-ELG-001", "message": f"Customer status is {customer.status}"})
    elif customer.status == "RESTRICTED":
        approval.append({"rule_id": "BR-CUS-003", "message": "Customer is restricted; manager approval required"})
    id_required = settings_svc.get(db, "customer.id_verification_required")
    if id_required is None:
        blocking.append({"rule_id": "POLICY_NOT_CONFIGURED",
                         "message": "Identification policy (customer.id_verification_required) has not been approved"})
    elif id_required and not customers_svc.has_valid_identification(db, customer.id, on):
        blocking.append({"rule_id": "BR-CUS-002", "message": "Customer has no verified, unexpired identification"})
    max_items = settings_svc.get(db, "contract.max_items", 1)
    if not items:
        blocking.append({"rule_id": "BR-ITM-004", "message": "At least one item is required"})
    if len(items) > max_items:
        blocking.append({"rule_id": "BR-ITM-004", "message": f"At most {max_items} item(s) per contract"})
    collateral = ZERO
    ltv_limits = [Decimal(product.max_ltv)]
    for it in items:
        if it.customer_id != customer.id:
            blocking.append({"rule_id": "FR-CTR-004", "message": f"Item {it.item_number} belongs to another customer"})
        if it.currency != product.currency:
            blocking.append({"rule_id": "AS-03", "message": f"Item {it.item_number} valued in {it.currency}, product is {product.currency}"})
        if it.status != "DRAFT":
            blocking.append({"rule_id": "BR-ITM-004", "message": f"Item {it.item_number} is {it.status}, not available"})
        on_other = db.execute(select(PawnContract.draft_number).join(ContractItem).where(
            ContractItem.item_id == it.id, ContractItem.active.is_(True),
            PawnContract.id != (contract_id or uuid.uuid4()))).scalar_one_or_none()
        if on_other:
            blocking.append({"rule_id": "BR-ITM-004", "message": f"Item {it.item_number} is already on contract {on_other}"})
        if not items_svc.valuation_ok(db, it):
            blocking.append({"rule_id": "FR-ITM-007", "message": f"Item {it.item_number}: collateral value above market value awaits approval"})
        if items_svc.open_incident(db, it.id):
            blocking.append({"rule_id": "BR-ITM-006", "message": f"Item {it.item_number} has an open incident"})
        cat = db.get(ItemCategory, it.category_id)
        if items_svc.photo_count(db, it.id, "INTAKE") < (cat.min_photos or 0):
            activation.append({"rule_id": "BR-ITM-003", "message": f"Item {it.item_number} needs {cat.min_photos} intake photo(s) before activation"})
        if cat.max_ltv is not None:
            ltv_limits.append(Decimal(cat.max_ltv))
        collateral += it.assessed_value
    if principal < product.min_principal or principal > product.max_principal:
        blocking.append({"rule_id": "BR-ELG-002",
                         "message": f"Principal must be between {product.min_principal} and {product.max_principal}"})
    ltv = (principal / collateral) if collateral > 0 else None
    max_ltv = min(ltv_limits)
    if ltv is None:
        blocking.append({"rule_id": "BR-ELG-002", "message": "Collateral value must be greater than zero"})
    elif ltv > max_ltv:
        approval.append({"rule_id": "BR-ELG-002", "message": f"LTV {ltv * 100:.2f}% exceeds maximum {max_ltv * 100:.2f}%"})
    # BR-ELG-001: limits on active contracts / exposure
    active_q = select(PawnContract).where(PawnContract.customer_id == customer.id, PawnContract.status.in_(ACTIVE_LIKE))
    limit = settings_svc.get(db, "customer.max_active_contracts")
    if limit is not None:
        n = db.execute(select(func.count()).select_from(active_q.subquery())).scalar()
        if n >= limit:
            blocking.append({"rule_id": "BR-ELG-001", "message": f"Customer already has {n} active contract(s); limit {limit}"})
    max_exp = settings_svc.per_currency(db, "customer.max_exposure", product.currency)
    if max_exp is not None:
        exposure = sum((ledger.component_sums(db, c.id)["PRINCIPAL"] for c in db.execute(active_q).scalars()
                        if c.currency == product.currency), ZERO)
        if exposure + principal > max_exp:
            approval.append({"rule_id": "BR-ELG-001", "message": f"Customer exposure {exposure + principal} exceeds {max_exp}"})
    threshold = settings_svc.per_currency(db, "approval.loan_threshold", product.currency)
    if threshold is None:
        approval.append({"rule_id": "BR-ELG-003", "message": "No loan approval threshold configured: every loan requires approval"})
    elif principal > threshold:
        approval.append({"rule_id": "BR-ELG-003", "message": f"Principal above approval threshold {threshold}"})
    return {"blocking": blocking, "approval": approval, "activation": activation, "ltv": ltv, "max_ltv": max_ltv,
            "collateral": collateral}


def _preview_dict(t: E.Terms, pv: E.Preview, product: LoanProduct, elig: dict) -> dict:
    q = quantum(t.currency)
    return {
        "currency": t.currency, "start_date": t.start_date.isoformat(), "maturity_date": pv.maturity_date.isoformat(),
        "grace_end_date": pv.grace_end_date.isoformat(),
        "origination_fees": [{"fee_code": f.fee_code, "amount": str(a), "deducted": f.deduct_from_disbursement}
                             for f, a in pv.origination_fees],
        "fees_deducted": str(pv.fees_deducted.quantize(q)), "net_disbursement": str(pv.net_disbursement.quantize(q)),
        "interest_to_maturity": str(pv.interest_to_maturity), "payoff_at_maturity": str(pv.payoff_at_maturity.quantize(q)),
        "ltv": str(elig["ltv"].quantize(Decimal("0.0001"))) if elig["ltv"] is not None else None,
        "max_ltv": str(elig["max_ltv"]), "collateral_value": str(elig["collateral"]),
        "explanation": pv.explanation, "blocking": elig["blocking"], "approval_required": elig["approval"],
        "activation_requirements": elig["activation"],
        "product": {"id": str(product.id), "code": product.code, "version": product.version, "name": product.name,
                    "interest_method": product.interest_method, "rate": str(product.rate), "rate_unit": product.rate_unit,
                    "is_illustrative": product.is_illustrative, "legal_review_reference": product.legal_review_reference},
    }


def preview(db: Session, actor: Actor, customer_id: uuid.UUID, item_ids: list[uuid.UUID], product_id: uuid.UUID,
            principal: Decimal, start: date | None, contract_id: uuid.UUID | None = None) -> dict:
    product = _active_product(db, product_id)
    principal = round_money(principal, product.currency)
    customer = customers_svc.get(db, actor, customer_id)
    items = [items_svc.get(db, actor, i) for i in item_ids]
    start = start or actor.business_date
    prm = products.params_from_product(product, products.fees_of(db, product))
    t = products.terms_for_start(db, prm, actor.branch_id, start, principal)
    try:
        pv = E.preview(t, principal)
    except E.CalculationError as exc:
        raise rule(exc.rule_id or "FR-CTR-001", str(exc))
    elig = eligibility(db, actor, customer, items, product, principal, start, contract_id)
    return _preview_dict(t, pv, product, elig)


# ------------------------------------------------------------------------------------------------ lifecycle


def create_draft(db: Session, actor: Actor, customer_id: uuid.UUID, item_ids: list[uuid.UUID], product_id: uuid.UUID,
                 principal: Decimal, start: date | None) -> tuple[PawnContract, dict]:
    if len(set(item_ids)) != len(item_ids):
        raise ApiError(422, "VALIDATION_ERROR", "Duplicate items")
    pv = preview(db, actor, customer_id, item_ids, product_id, principal, start)
    if pv["blocking"]:
        b = pv["blocking"][0]
        raise rule(b["rule_id"], "; ".join(x["message"] for x in pv["blocking"]), blocking=pv["blocking"])
    product = db.get(LoanProduct, product_id)
    c = PawnContract(branch_id=actor.branch_id, draft_number=next_number(db, actor.branch_id, "draft", actor.business_date),
                     customer_id=customer_id, loan_product_id=product.id, status="DRAFT", currency=product.currency,
                     requested_principal=round_money(principal, product.currency),
                     requested_start_date=start or actor.business_date, created_by=actor.user_id,
                     ltv=Decimal(pv["ltv"]) if pv["ltv"] else None)
    db.add(c)
    db.flush()
    for iid in item_ids:
        it = items_svc.get(db, actor, iid, lock=True)
        db.add(ContractItem(contract_id=c.id, item_id=it.id, assessed_value_at_pledge=it.assessed_value, active=True))
    db.flush()
    audit(db, actor, "contract.create", entity_type="contract", entity_id=c.id, contract_id=c.id,
          after={**snapshot(c, ["draft_number", "customer_id", "loan_product_id", "requested_principal", "currency"]),
                 "items": [str(i) for i in item_ids], "ltv": pv["ltv"]}, amount=c.requested_principal)
    return c, pv


def submit(db: Session, actor: Actor, contract_id: uuid.UUID, reason: str | None) -> PawnContract:
    c = get(db, actor, contract_id, lock=True)
    if c.status != "DRAFT":
        raise invalid_state(f"Contract is {c.status}, only drafts can be submitted")
    item_ids = [ci.item_id for ci, _ in contract_items(db, c.id) if ci.active]
    pv = preview(db, actor, c.customer_id, item_ids, c.loan_product_id, c.requested_principal, c.requested_start_date, c.id)
    if pv["blocking"]:
        raise rule(pv["blocking"][0]["rule_id"], "; ".join(x["message"] for x in pv["blocking"]), blocking=pv["blocking"])
    c.submitted_at = datetime.now(timezone.utc)
    c.approval_reasons = pv["approval_required"]
    if pv["approval_required"]:
        c.status = "PENDING_APPROVAL"
        req = approvals.create(db, actor, "LOAN_LIMIT", "contract", c.id,
                               f"Approve loan {c.draft_number} for {c.requested_principal} {c.currency}",
                               reason or "; ".join(x["message"] for x in pv["approval_required"]),
                               amount=c.requested_principal, currency=c.currency,
                               payload={"reasons": pv["approval_required"], "ltv": pv["ltv"], "preview": pv},
                               exclude=[c.created_by])
        c.approval_request_id = req.id
    else:
        c.status = "APPROVED"
        c.approved_at = datetime.now(timezone.utc)
    audit(db, actor, "contract.submit", entity_type="contract", entity_id=c.id, contract_id=c.id,
          after={"status": c.status, "approval_reasons": pv["approval_required"]}, reason=reason)
    return c


def _exec_loan(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    c = db.execute(select(PawnContract).where(PawnContract.id == req.entity_id).with_for_update()).scalar_one()
    if c.status != "PENDING_APPROVAL":
        raise invalid_state("Contract is not pending approval")
    c.status, c.approved_by, c.approved_at = "APPROVED", actor.user_id, datetime.now(timezone.utc)
    audit(db, actor, "contract.approve", entity_type="contract", entity_id=c.id, contract_id=c.id, approval_request_id=req.id)
    notifications.notify_permission(db, c.branch_id, "loan.disburse", "SYSTEM", f"Loan {c.draft_number} approved for disbursement",
                                    link=f"/contracts/{c.id}", dedupe_key=f"disburse:{c.id}")
    return {"contract_status": c.status}


def _reject_loan(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    c = db.execute(select(PawnContract).where(PawnContract.id == req.entity_id).with_for_update()).scalar_one()
    if c.status == "PENDING_APPROVAL":
        c.status = "DRAFT"
        audit(db, actor, "contract.approval_rejected", entity_type="contract", entity_id=c.id, contract_id=c.id,
              approval_request_id=req.id, reason=req.decision_note)
    return {"contract_status": c.status}


def cancel(db: Session, actor: Actor, contract_id: uuid.UUID, reason: str) -> PawnContract:
    """FR-CTR-013 / BR-CTR-002: cancel before disbursement only; items returned to the customer."""
    c = get(db, actor, contract_id, lock=True)
    if c.status not in ("DRAFT", "PENDING_APPROVAL", "APPROVED"):
        raise invalid_state("Contracts with a posted disbursement cannot be cancelled (BR-CTR-002)")
    before = c.status
    for req in approvals.pending_for(db, "contract", c.id):
        approvals.cancel_system(db, actor, req, f"Contract cancelled: {reason}")
    for ci, it in contract_items(db, c.id):
        if ci.active:
            ci.active = False
            if it.status == "DRAFT":
                items_svc.transition(it, "RETURNED")
    c.status, c.cancel_reason, c.closed_at = "CANCELLED", reason, datetime.now(timezone.utc)
    audit(db, actor, "contract.cancel", entity_type="contract", entity_id=c.id, contract_id=c.id,
          before={"status": before}, after={"status": "CANCELLED"}, reason=reason)
    return c


def new_terms_row(db: Session, actor: Actor, c: PawnContract, product: LoanProduct, prm: dict, t: E.Terms, version: int,
                  reason: str) -> ContractTerms:
    row = ContractTerms(contract_id=c.id, version_no=version, reason=reason, effective_from=t.accrual_start_date,
                        principal_at_start=t.principal_at_start, start_date=t.start_date,
                        accrual_start_date=t.accrual_start_date, maturity_date=t.maturity_date,
                        grace_end_date=t.grace_end_date, interest_method=t.interest_method, rate=t.rate,
                        rate_unit=t.rate_unit, params=prm, product_id=product.id, product_code=product.code,
                        product_version=product.version, created_by=actor.user_id)
    db.add(row)
    db.flush()
    return row


def activate(db: Session, actor: Actor, contract_id: uuid.UUID, method: str, session_id: uuid.UUID | None,
             reference: str | None) -> dict:
    """FR-CTR-008: disburse and activate in one transaction (SRS §8.16)."""
    c = get(db, actor, contract_id, lock=True)
    if c.status != "APPROVED":
        raise invalid_state(f"Contract must be Approved to disburse (current status {c.status})")
    allowed = settings_svc.get(db, "payment.methods") or ["CASH"]
    if method not in allowed:
        raise rule("FR-PAY-004", f"Method {method} is not an accepted payment method")
    if method != "CASH" and not (reference and reference.strip()):
        raise ApiError(422, "VALIDATION_ERROR", "A reference is required for non-cash disbursements",
                       errors=[{"field": "reference", "message": "Required"}], rule_id="FR-PAY-004")
    product = db.get(LoanProduct, c.loan_product_id)
    customer = customers_svc.get(db, actor, c.customer_id)
    pairs = [(ci, it) for ci, it in contract_items(db, c.id) if ci.active]
    items = [db.execute(select(PawnItem).where(PawnItem.id == it.id).with_for_update()).scalar_one() for _, it in pairs]
    start = actor.business_date
    elig = eligibility(db, actor, customer, items, product, c.requested_principal, start, c.id)
    blocking = list(elig["blocking"]) + list(elig["activation"])
    if blocking:
        raise rule(blocking[0]["rule_id"], "; ".join(b["message"] for b in blocking), blocking=blocking)
    if product.status != "ACTIVE":
        raise rule("BR-INT-001", "The loan product is no longer active; cancel and recreate the contract")
    prm = products.params_from_product(product, products.fees_of(db, product))
    t = products.terms_for_start(db, prm, c.branch_id, start, c.requested_principal)
    pv = E.preview(t, c.requested_principal)
    session = cash.open_session_for(db, actor, session_id, c.currency) if method == "CASH" else None
    if session is not None and pv.net_disbursement > cash.expected_balance(db, session.id):
        raise ApiError(422, "INSUFFICIENT_CASH", "The drawer does not hold enough cash for this disbursement",
                       rule_id="FR-CTR-008")
    c.contract_number = next_number(db, c.branch_id, "contract", start)
    c.ticket_number = next_number(db, c.branch_id, "ticket", start)
    terms = new_terms_row(db, actor, c, product, prm, t, 1, "ORIGINAL")
    c.current_terms_id, c.maturity_date, c.grace_end_date = terms.id, t.maturity_date, t.grace_end_date
    c.interest_paid_to, c.overdue_charged_to = start, None
    ledger.post_charge(db, c, terms.id, "PRINCIPAL", c.requested_principal, start, "ACTIVATION", c.id, actor.user_id)
    deducted = []
    for f, amt in pv.origination_fees:
        if amt > 0:
            ledger.post_charge(db, c, terms.id, "FEE", amt, start, "ACTIVATION", c.id, actor.user_id, fee_code=f.fee_code,
                               detail={"calc_type": f.calc_type, "value": str(f.value)})
            if f.deduct_from_disbursement:
                deducted.append((f, amt))
    db.flush()
    if deducted:
        total = sum(a for _, a in deducted)
        p = Payment(branch_id=c.branch_id, receipt_number=next_number(db, c.branch_id, "receipt", start), contract_id=c.id,
                    payment_type="ORIGINATION_DEDUCTION", amount=total, currency=c.currency, method="NETTED",
                    business_date=start, terms_id=terms.id, recorded_by=actor.user_id,
                    interest_paid_to_before=start, interest_paid_to_after=start, status_before="APPROVED",
                    notes="Origination fees deducted from disbursement")
        db.add(p)
        db.flush()
        db.add(PaymentAllocation(payment_id=p.id, contract_id=c.id, component="FEE", amount=total))
    if session is not None:
        cash.add_movement(db, actor, session, "OUT", "LOAN_DISBURSEMENT", pv.net_disbursement, "CONTRACT", c.id, c.id,
                          c.contract_number)
    c.status, c.activated_by, c.activated_at = "ACTIVE", actor.user_id, datetime.now(timezone.utc)
    c.disbursement_method, c.disbursement_reference = method, reference
    c.net_disbursed, c.disbursement_session_id = pv.net_disbursement, session.id if session else None
    for it in items:
        prev = items_svc.transition(it, "IN_CUSTODY")
        items_svc.record_movement(db, actor, it, "INTAKE", None, f"Pledged under {c.contract_number}; intake pending",
                                  "contract", c.id, prev)
    jobs.enqueue(db, "documents.contract", {"contract_id": str(c.id), "user_id": str(actor.user_id)},
                 f"docs:activation:{c.id}")
    notifications.notify_permission(db, c.branch_id, "custody.manage", "INTAKE_TASK",
                                    f"Confirm intake for {c.contract_number}", f"{len(items)} item(s) awaiting storage",
                                    link="/inventory/intake", dedupe_key=f"intake:{c.id}")
    audit(db, actor, "contract.activate", entity_type="contract", entity_id=c.id, contract_id=c.id,
          after={"contract_number": c.contract_number, "ticket_number": c.ticket_number, "method": method,
                 "net_disbursed": pv.net_disbursement, "terms_version": 1, "maturity": t.maturity_date},
          amount=c.requested_principal)
    return {"contract": serialize(db, actor, c), "net_disbursed": str(pv.net_disbursement),
            "fees": [{"fee_code": f.fee_code, "amount": str(a), "deducted": f.deduct_from_disbursement} for f, a in pv.origination_fees]}


# ------------------------------------------------------------------------------------------------ quotes


def quote_dict(c: PawnContract, terms: ContractTerms, q: E.Quote, today: date) -> dict:
    qn = quantum(c.currency)
    return {
        "contract_id": str(c.id), "as_of": q.as_of.isoformat(), "currency": c.currency, "is_estimate": q.as_of > today,
        "valid_for_business_date": today.isoformat(), "terms_version": terms.version_no,
        "principal": str(q.principal.quantize(qn)), "interest_posted": str(q.interest_posted.quantize(qn)),
        "interest_accrued": str(q.interest_accrued), "fees_due": str(q.fees_due.quantize(qn)),
        "overdue_posted": str(q.overdue_posted.quantize(qn)), "overdue_accrued": str(q.overdue_accrued),
        "cash_rounding_due": str(q.cash_rounding_due.quantize(qn)), "credit_held": str(q.credit.quantize(qn)),
        "total": str(q.payoff.quantize(qn)), "cash_rounding_adjustment": str(q.cash_rounding_adjustment.quantize(qn)),
        "cash_payable": str(q.cash_payable.quantize(qn)), "condition": q.condition, "days_overdue": q.days_overdue,
        "interest_detail": q.interest.detail, "interest_period": [q.interest.period_from.isoformat() if q.interest.period_from else None,
                                                                  q.interest.period_to.isoformat() if q.interest.period_to else None],
        "overdue_detail": q.overdue.detail, "explanation": q.explanation,
        "maturity_date": terms.maturity_date.isoformat(), "grace_end_date": terms.grace_end_date.isoformat(),
        "interest_paid_to": c.interest_paid_to.isoformat() if c.interest_paid_to else None,
    }


def last_posting_date(db: Session, c: PawnContract) -> date | None:
    return db.execute(select(func.max(Payment.business_date)).where(Payment.contract_id == c.id,
                                                                    Payment.status == "POSTED")).scalar()


def quote(db: Session, actor: Actor, contract_id: uuid.UUID, as_of: date | None = None, cash_method: bool = False) -> dict:
    c = get(db, actor, contract_id)
    if c.status not in ("ACTIVE", "FORFEITURE_REVIEW", "REDEMPTION_PAID", "FORFEITED"):
        raise invalid_state(f"No quote for a contract in status {c.status}")
    as_of = as_of or actor.business_date
    last = last_posting_date(db, c)
    if last and as_of < last:
        raise ApiError(422, "VALIDATION_ERROR", "Quote date is before the last posting date")
    terms = ledger.current_terms(db, c)
    if as_of < terms.accrual_start_date:
        raise ApiError(422, "VALIDATION_ERROR", "Quote date is before the current term start")
    q = E.quote(ledger.engine_terms(terms), ledger.state(db, c, terms), as_of, cash=cash_method)
    return quote_dict(c, terms, q, actor.business_date)


# ------------------------------------------------------------------------------------------------ serialisation


def serialize(db: Session, actor: Actor, c: PawnContract, with_quote: bool = False) -> dict:
    cust = db.get(Customer, c.customer_id)
    product = db.get(LoanProduct, c.loan_product_id)
    today = actor.business_date or date.today()
    cond = None
    if c.status in ACTIVE_LIKE and c.maturity_date:
        cond = E.condition(today, c.maturity_date, c.grace_end_date)
    out = {
        "id": str(c.id), "draft_number": c.draft_number, "contract_number": c.contract_number,
        "ticket_number": c.ticket_number, "status": c.status, "condition": cond, "currency": c.currency,
        "principal": str(c.requested_principal), "customer": {"id": str(cust.id), "customer_number": cust.customer_number,
                                                              "full_name_en": cust.full_name_en, "status": cust.status},
        "product": {"id": str(product.id), "code": product.code, "version": product.version, "name": product.name,
                    "is_illustrative": product.is_illustrative},
        "start_date": None,
        "maturity_date": c.maturity_date.isoformat() if c.maturity_date else None,
        "grace_end_date": c.grace_end_date.isoformat() if c.grace_end_date else None,
        "days_to_maturity": (c.maturity_date - today).days if c.maturity_date else None,
        "days_overdue": E.days_overdue(today, c.grace_end_date) if c.grace_end_date and c.status in ACTIVE_LIKE else 0,
        "renewal_count": c.renewal_count, "ltv": str(c.ltv) if c.ltv is not None else None,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "activated_at": c.activated_at.isoformat() if c.activated_at else None,
        "approval_request_id": str(c.approval_request_id) if c.approval_request_id else None,
        "approval_reasons": c.approval_reasons, "row_version": c.row_version,
        "net_disbursed": str(c.net_disbursed) if c.net_disbursed is not None else None,
    }
    if c.current_terms_id:
        t = ledger.current_terms(db, c)
        out["start_date"] = t.start_date.isoformat()
        out["terms_version"] = t.version_no
    if with_quote and c.status in ("ACTIVE", "FORFEITURE_REVIEW", "REDEMPTION_PAID"):
        try:
            out["quote"] = quote(db, actor, c.id)
        except ApiError:
            out["quote"] = None
    return out


def detail(db: Session, actor: Actor, contract_id: uuid.UUID) -> dict:
    c = get(db, actor, contract_id)
    out = serialize(db, actor, c, with_quote=True)
    users = dict(db.execute(select(User.id, User.display_name)).all())
    out["items"] = [{**items_svc.serialize(db, actor, it), "assessed_value_at_pledge": str(ci.assessed_value_at_pledge),
                     "active": ci.active} for ci, it in contract_items(db, c.id)]
    out["terms"] = [{"id": str(t.id), "version_no": t.version_no, "reason": t.reason, "effective_from": t.effective_from.isoformat(),
                     "principal_at_start": str(t.principal_at_start), "start_date": t.start_date.isoformat(),
                     "maturity_date": t.maturity_date.isoformat(), "grace_end_date": t.grace_end_date.isoformat(),
                     "interest_method": t.interest_method, "rate": str(t.rate), "rate_unit": t.rate_unit,
                     "product_code": t.product_code, "product_version": t.product_version, "params": t.params,
                     "is_current": t.id == c.current_terms_id}
                    for t in db.execute(select(ContractTerms).where(ContractTerms.contract_id == c.id)
                                        .order_by(ContractTerms.version_no)).scalars()]
    out["created_by"] = users.get(c.created_by)
    out["approved_by"] = users.get(c.approved_by)
    out["activated_by"] = users.get(c.activated_by)
    out["disbursement"] = {"method": c.disbursement_method, "reference": c.disbursement_reference,
                           "net_disbursed": str(c.net_disbursed) if c.net_disbursed is not None else None}
    if c.status in ("DRAFT", "PENDING_APPROVAL", "APPROVED"):
        try:
            out["preview"] = preview(db, actor, c.customer_id, [ci.item_id for ci, _ in contract_items(db, c.id) if ci.active],
                                     c.loan_product_id, c.requested_principal, actor.business_date, c.id)
        except ApiError as exc:
            out["preview"] = {"error": exc.detail}
    return out


def ledger_view(db: Session, actor: Actor, contract_id: uuid.UUID) -> dict:
    c = get(db, actor, contract_id)
    terms_no = {t.id: t.version_no for t in db.execute(select(ContractTerms).where(ContractTerms.contract_id == c.id)).scalars()}
    charges = [{"id": str(x.id), "component": x.component, "amount": str(x.amount), "business_date": x.business_date.isoformat(),
                "period_from": x.period_from.isoformat() if x.period_from else None,
                "period_to": x.period_to.isoformat() if x.period_to else None, "fee_code": x.fee_code,
                "source_type": x.source_type, "status": x.status, "terms_version": terms_no.get(x.terms_id),
                "calc_detail": x.calc_detail}
               for x in db.execute(select(LoanCharge).where(LoanCharge.contract_id == c.id)
                                   .order_by(LoanCharge.created_at, LoanCharge.component)).scalars()]
    pays = db.execute(select(Payment).where(Payment.contract_id == c.id).order_by(Payment.created_at)).scalars().all()
    allocs: dict = {}
    for a in db.execute(select(PaymentAllocation).where(PaymentAllocation.contract_id == c.id)).scalars():
        allocs.setdefault(a.payment_id, []).append({"component": a.component, "amount": str(a.amount), "status": a.status})
    payments = [{"id": str(p.id), "receipt_number": p.receipt_number, "payment_type": p.payment_type, "amount": str(p.amount),
                 "method": p.method, "reference": p.external_reference, "business_date": p.business_date.isoformat(),
                 "status": p.status, "allocations": allocs.get(p.id, []), "cash_rounding": str(p.cash_rounding)}
                for p in pays]
    sums = ledger.component_sums(db, c.id)
    return {"charges": charges, "payments": payments,
            "balances": {k: str(v) for k, v in sums.items() if k in ("PRINCIPAL", "INTEREST", "FEE", "OVERDUE", "CASH_ROUNDING")}}


def timeline(db: Session, actor: Actor, contract_id: uuid.UUID) -> list[dict]:
    """FR-CTR-012: chronological events with users."""
    from app.models.auth import AuditLog
    c = get(db, actor, contract_id)
    item_ids = [str(ci.item_id) for ci, _ in contract_items(db, c.id)]
    q = select(AuditLog).where(or_(AuditLog.contract_id == c.id, AuditLog.entity_id == str(c.id),
                                   (AuditLog.entity_type == "item") & AuditLog.entity_id.in_(item_ids or ["-"])))
    return [{"at": a.occurred_at.isoformat(), "action": a.action, "user": a.username, "entity_type": a.entity_type,
             "details": a.after, "reason": a.reason, "amount": str(a.amount) if a.amount is not None else None}
            for a in db.execute(q.order_by(AuditLog.occurred_at, AuditLog.id)).scalars()]


def list_query(actor: Actor, status: str | None, condition: str | None, q: str | None, customer_id: uuid.UUID | None,
               maturity_from: date | None, maturity_to: date | None):
    today = actor.business_date
    stmt = select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids))
    if status:
        stmt = stmt.where(PawnContract.status.in_(status.split(",")))
    if customer_id:
        stmt = stmt.where(PawnContract.customer_id == customer_id)
    if maturity_from:
        stmt = stmt.where(PawnContract.maturity_date >= maturity_from)
    if maturity_to:
        stmt = stmt.where(PawnContract.maturity_date <= maturity_to)
    if condition:
        stmt = stmt.where(PawnContract.status.in_(ACTIVE_LIKE))
        if condition == "CURRENT":
            stmt = stmt.where(PawnContract.maturity_date > today)
        elif condition == "MATURED":
            stmt = stmt.where(PawnContract.maturity_date == today)
        elif condition == "IN_GRACE":
            stmt = stmt.where(PawnContract.maturity_date < today, PawnContract.grace_end_date >= today)
        elif condition == "OVERDUE":
            stmt = stmt.where(PawnContract.grace_end_date < today)
    if q:
        sub = select(Customer.id).where(or_(Customer.full_name_en.ilike(f"%{q}%"), Customer.customer_number.ilike(f"%{q}%")))
        stmt = stmt.where(or_(PawnContract.contract_number.ilike(f"%{q}%"), PawnContract.ticket_number.ilike(f"%{q}%"),
                              PawnContract.draft_number.ilike(f"%{q}%"), PawnContract.customer_id.in_(sub)))
    return stmt


def customer_overview(db: Session, actor: Actor, cust: Customer) -> dict:
    """FR-CUS-007/008: contracts with engine-computed balances, payments, renewals, items, notices."""
    contracts = db.execute(select(PawnContract).where(PawnContract.customer_id == cust.id)
                           .order_by(PawnContract.created_at.desc())).scalars().all()
    out_contracts, totals = [], {}
    for c in contracts:
        s = serialize(db, actor, c, with_quote=True)
        out_contracts.append(s)
        if s.get("quote"):
            totals.setdefault(c.currency, ZERO)
            totals[c.currency] += Decimal(s["quote"]["total"])
    ids = [c.id for c in contracts]
    payments = [{"id": str(p.id), "receipt_number": p.receipt_number, "contract_id": str(p.contract_id),
                 "payment_type": p.payment_type, "amount": str(p.amount), "currency": p.currency, "method": p.method,
                 "business_date": p.business_date.isoformat(), "status": p.status}
                for p in db.execute(select(Payment).where(Payment.contract_id.in_(ids or [uuid.uuid4()]))
                                    .order_by(Payment.created_at.desc())).scalars()]
    renewals = [{"contract_id": str(r.contract_id), "renewal_no": r.renewal_no, "renewal_date": r.renewal_date.isoformat(),
                 "new_maturity": r.new_maturity.isoformat(), "amount_paid": str(r.amount_paid)}
                for r in db.execute(select(ContractRenewal).where(ContractRenewal.contract_id.in_(ids or [uuid.uuid4()]))).scalars()]
    notices = [{"contract_id": str(n.contract_id), "notice_number": n.notice_number, "notice_type": n.notice_type,
                "issued_at": n.issued_at.isoformat(), "delivery_method": n.delivery_method}
               for n in db.execute(select(CustomerNotice).where(CustomerNotice.contract_id.in_(ids or [uuid.uuid4()]))).scalars()]
    item_rows = [items_svc.serialize(db, actor, i) for i in db.execute(select(PawnItem).where(
        PawnItem.customer_id == cust.id).order_by(PawnItem.created_at.desc())).scalars()]
    return {"contracts": out_contracts, "payments": payments, "renewals": renewals, "notices": notices,
            "items": item_rows, "outstanding_by_currency": {k: str(v) for k, v in totals.items()}}


approvals.register("LOAN_LIMIT", _exec_loan, _reject_loan, link=lambda r: f"/contracts/{r.entity_id}")
