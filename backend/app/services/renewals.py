"""Renewal and extension (FR-REN-001…007, FR-CALC-011, BR-REN-001/002, BR-INT-004)."""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calc import engine as E
from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError, invalid_state, rule
from app.core.money import ZERO, quantum, round_money
from app.core.numbering import next_number
from app.models.auth import ApprovalRequest
from app.models.config import LoanProduct
from app.models.contracts import ContractRenewal, ContractTerms, PawnContract, Payment, PaymentAllocation
from app.models.customers import Customer
from app.services import approvals, cash, contracts as contracts_svc, items as items_svc, jobs, ledger, products
from app.services import payments as payments_svc
from app.services import settings as settings_svc


def _new_base(db: Session, c: PawnContract, terms: ContractTerms) -> tuple[dict, LoanProduct]:
    """Terms for the new version: current terms, or the latest active product version if the rule says so."""
    rr = terms.params["renewal_rule"]
    product = db.get(LoanProduct, terms.product_id)
    if rr.get("terms_source") == "LATEST_PRODUCT_VERSION":
        latest = db.execute(select(LoanProduct).where(LoanProduct.code == terms.product_code,
                                                      LoanProduct.status == "ACTIVE")).scalar_one_or_none()
        if latest is not None:
            return products.params_from_product(latest, products.fees_of(db, latest)), latest
    return terms.params, product


def _balances_after(rq: E.RenewalQuote) -> dict:
    due = rq.quote.components_due()
    fee_total = sum((a for _, a in rq.renewal_fees), ZERO)
    return {"PRINCIPAL": str(rq.new_principal),
            "INTEREST": str(due["INTEREST"] - rq.required.get("INTEREST", ZERO) - rq.capitalised_interest),
            "FEE": str(due["FEE"] + fee_total - rq.required.get("FEE", ZERO) - fee_total),
            "OVERDUE": str(due["OVERDUE"] - rq.required.get("OVERDUE", ZERO))}


def reappraisals(db: Session, c: PawnContract, terms: ContractTerms) -> list[dict]:
    """FR-REN-007: per active item, the original (pledge) value and the latest re-appraisal in the current term."""
    from app.models.items import ItemAppraisal
    out = []
    for ci, it in contracts_svc.contract_items(db, c.id):
        if not ci.active:
            continue
        latest = db.execute(select(ItemAppraisal).where(
            ItemAppraisal.item_id == it.id, ItemAppraisal.contract_id == c.id, ItemAppraisal.stage == "REAPPRAISAL",
            ItemAppraisal.business_date >= terms.effective_from).order_by(ItemAppraisal.created_at.desc()).limit(1)).scalar_one_or_none()
        out.append({"item_id": str(it.id), "item_number": it.item_number, "description": it.description,
                    "pledge_value": str(ci.assessed_value_at_pledge), "currency": it.currency, "category_id": str(it.category_id),
                    "reappraisal": None if latest is None else {
                        "assessed_value": str(latest.assessed_value), "market_value": str(latest.market_value),
                        "condition_grade": latest.condition_grade, "business_date": latest.business_date.isoformat(),
                        "valuation_basis": latest.valuation_basis}})
    return out


def _reappraisal_rules(db: Session, c: PawnContract, terms: ContractTerms, fails: list, approval: list) -> None:
    from app.models.config import ItemCategory
    rows = reappraisals(db, c, terms)
    if settings_svc.get(db, "renewal.reappraisal_required", False):
        for r in rows:
            if r["reappraisal"] is None:
                fails.append({"rule_id": "FR-REN-007", "message": f"Item {r['item_number']} must be re-appraised before renewal"})
    if rows and all(r["reappraisal"] for r in rows):
        collateral = sum(Decimal(r["reappraisal"]["assessed_value"]) for r in rows)
        limits = [Decimal(str(terms.params["max_ltv"]))] if terms.params.get("max_ltv") is not None else []
        for r in rows:
            cat = db.get(ItemCategory, uuid.UUID(r["category_id"]))
            if cat is not None and cat.max_ltv is not None:
                limits.append(Decimal(cat.max_ltv))
        principal = ledger.state(db, c, terms).principal
        if limits and (collateral <= 0 or principal / collateral > min(limits)):
            approval.append({"rule_id": "FR-REN-007", "message": f"Re-appraised collateral {collateral} {c.currency} puts the "
                             f"loan of {principal} above the loan-to-value limit {min(limits)}"})


def reappraise(db: Session, actor: Actor, contract_id: uuid.UUID, item_id: uuid.UUID, data: dict):
    """Record a new appraisal for renewal; the item's original appraisal and the contract principal never change."""
    from app.models.items import ItemAppraisal
    c = contracts_svc.get(db, actor, contract_id, lock=True)
    if c.status not in ("ACTIVE", "FORFEITURE_REVIEW"):
        raise invalid_state(f"Items cannot be re-appraised on a contract in status {c.status}")
    pair = next(((ci, it) for ci, it in contracts_svc.contract_items(db, c.id) if it.id == item_id and ci.active), None)
    if pair is None:
        raise ApiError(404, "NOT_FOUND", "Item is not pledged on this contract")
    it = pair[1]
    market, assessed = round_money(data["market_value"], it.currency), round_money(data["assessed_value"], it.currency)
    if assessed <= 0 or market <= 0:
        raise ApiError(422, "VALIDATION_ERROR", "Values must be greater than zero")
    if assessed > market:
        raise rule("FR-ITM-007", "Collateral value cannot exceed the estimated market value at re-appraisal")
    rec = ItemAppraisal(item_id=it.id, stage="REAPPRAISAL", contract_id=c.id, business_date=actor.business_date,
                        condition_grade=data["condition_grade"], condition_notes=data.get("condition_notes"),
                        market_value=market, assessed_value=assessed, valuation_basis=data["valuation_basis"],
                        attributes={}, appraised_by=actor.user_id)
    db.add(rec)
    db.flush()
    audit(db, actor, "item.reappraisal", entity_type="item", entity_id=it.id, contract_id=c.id,
          before={"assessed_value_at_pledge": pair[0].assessed_value_at_pledge},
          after={"market_value": market, "assessed_value": assessed, "condition_grade": rec.condition_grade,
                 "valuation_basis": rec.valuation_basis}, amount=assessed)
    return rec


def eligibility(db: Session, actor: Actor, c: PawnContract, as_of: date) -> dict:
    """FR-REN-001 / BR-REN-001: returns failing rules and whether approval is required."""
    terms = ledger.current_terms(db, c)
    rr = terms.params["renewal_rule"]
    fails, approval = [], []
    if c.status != "ACTIVE":
        fails.append({"rule_id": "BR-REN-001", "message": f"Contract status is {c.status}" +
                      (" (forfeiture review in progress)" if c.status == "FORFEITURE_REVIEW" else "")})
    cust = db.get(Customer, c.customer_id)
    if cust.status == "BLOCKED":
        fails.append({"rule_id": "BR-REN-001", "message": "Customer is blocked"})
    for ci, it in contracts_svc.contract_items(db, c.id):
        if ci.active and (it.status != "IN_CUSTODY" or not it.intake_confirmed_at):
            fails.append({"rule_id": "BR-REN-001", "message": f"Item {it.item_number} is not confirmed in custody ({it.status})"})
        if ci.active and items_svc.open_incident(db, it.id):
            fails.append({"rule_id": "BR-ITM-006", "message": f"Item {it.item_number} has an open incident"})
    if c.renewal_count >= int(rr.get("max_renewals", 0)):
        approval.append({"rule_id": "FR-REN-004", "message": f"Maximum renewals ({rr.get('max_renewals')}) reached"})
    if c.grace_end_date and as_of > c.grace_end_date and rr.get("post_grace_requires_approval", True):
        approval.append({"rule_id": "BR-REN-001", "message": "Renewal after grace end requires approval"})
    _reappraisal_rules(db, c, terms, fails, approval)
    return {"eligible": not fails, "failing": fails, "approval_required": approval,
            "reappraisal_required": bool(settings_svc.get(db, "renewal.reappraisal_required", False))}


def _approved_request(db: Session, c: PawnContract) -> ApprovalRequest | None:
    used = select(ContractRenewal.approval_request_id).where(ContractRenewal.approval_request_id.is_not(None))
    return db.execute(select(ApprovalRequest).where(
        ApprovalRequest.entity_type == "contract", ApprovalRequest.entity_id == c.id,
        ApprovalRequest.request_type == "RENEWAL_EXCEPTION", ApprovalRequest.status == "EXECUTED",
        ApprovalRequest.id.not_in(used)).order_by(ApprovalRequest.decided_at.desc())).scalars().first()


def quote(db: Session, actor: Actor, contract_id: uuid.UUID, as_of: date | None, principal_reduction: Decimal = ZERO,
          capitalise: bool = False, cash_method: bool = False) -> dict:
    c = contracts_svc.get(db, actor, contract_id)
    as_of = as_of or actor.business_date
    elig = eligibility(db, actor, c, as_of)
    if c.status not in ("ACTIVE", "FORFEITURE_REVIEW"):
        return {"eligibility": elig}
    terms = ledger.current_terms(db, c)
    prm, _product = _new_base(db, c, terms)
    base = products.terms_for_start(db, prm, c.branch_id, as_of, Decimal("1"))
    hol, nww = products.calendar(db, c.branch_id)
    try:
        rq = E.renewal_quote(ledger.engine_terms(terms), ledger.state(db, c, terms), as_of,
                             principal_reduction=principal_reduction, capitalise=capitalise,
                             capitalisation_permitted=bool(settings_svc.get(db, "calc.capitalisation_permitted", False)),
                             cash=cash_method, new_terms=base, holidays=hol, non_working_weekdays=nww)
    except E.CalculationError as exc:
        raise rule(exc.rule_id or "BR-REN-002", str(exc))
    qn = quantum(c.currency)
    return {
        "eligibility": elig, "as_of": as_of.isoformat(), "currency": c.currency,
        "required": {k: str(v.quantize(qn)) for k, v in rq.required.items()},
        "renewal_fees": [{"fee_code": f.fee_code, "amount": str(a)} for f, a in rq.renewal_fees],
        "principal_reduction": str(rq.principal_reduction.quantize(qn)),
        "capitalised_interest": str(rq.capitalised_interest.quantize(qn)),
        "amount": str(rq.amount.quantize(qn)), "cash_rounding_adjustment": str(rq.cash_rounding_adjustment.quantize(qn)),
        "cash_payable": str(rq.cash_payable.quantize(qn)), "new_principal": str(rq.new_principal.quantize(qn)),
        "new_start_date": rq.new_start_date.isoformat(), "new_maturity_date": rq.new_maturity_date.isoformat(),
        "new_grace_end_date": rq.new_grace_end_date.isoformat(), "previous_maturity": terms.maturity_date.isoformat(),
        "renewal_no": c.renewal_count + 1, "explanation": rq.explanation,
        "approved_exception": bool(_approved_request(db, c)),
        "capitalisation_available": bool(prm["renewal_rule"].get("capitalisation")) and
        bool(settings_svc.get(db, "calc.capitalisation_permitted", False)),
        "principal_reduction_allowed": bool(prm["renewal_rule"].get("principal_reduction_allowed")),
        "items": reappraisals(db, c, terms),
    }


def request_exception(db: Session, actor: Actor, contract_id: uuid.UUID, reason: str) -> ApprovalRequest:
    c = contracts_svc.get(db, actor, contract_id)
    elig = eligibility(db, actor, c, actor.business_date)
    if elig["failing"]:
        raise rule(elig["failing"][0]["rule_id"], "; ".join(f["message"] for f in elig["failing"]))
    if not elig["approval_required"]:
        raise invalid_state("This renewal does not require approval")
    return approvals.create(db, actor, "RENEWAL_EXCEPTION", "contract", c.id,
                            f"Renewal exception for {c.contract_number}", reason,
                            payload={"reasons": elig["approval_required"]})


def post(db: Session, actor: Actor, contract_id: uuid.UUID, amount: Decimal, method: str, reference: str | None,
         session_id: uuid.UUID | None, idempotency_key: str, principal_reduction: Decimal = ZERO,
         capitalise: bool = False) -> dict:
    """FR-REN-003: atomic renewal — charges to date, renewal fee, payment, new term version, maturity."""
    c = contracts_svc.get(db, actor, contract_id, lock=True)
    as_of = actor.business_date
    elig = eligibility(db, actor, c, as_of)
    if elig["failing"]:
        raise rule(elig["failing"][0]["rule_id"], "; ".join(f["message"] for f in elig["failing"]), failing=elig["failing"])
    approval = None
    if elig["approval_required"]:
        approval = _approved_request(db, c)
        if approval is None:
            pending = approvals.pending_for(db, "contract", c.id, "RENEWAL_EXCEPTION")
            req = pending[0] if pending else approvals.create(
                db, actor, "RENEWAL_EXCEPTION", "contract", c.id, f"Renewal exception for {c.contract_number}",
                "; ".join(x["message"] for x in elig["approval_required"]), payload={"reasons": elig["approval_required"]})
            # persist the auto-created request (SRS §9.1 APPROVAL_REQUIRED includes its id) and release the key
            from app.models.system import IdempotencyKey
            db.execute(IdempotencyKey.__table__.delete().where(IdempotencyKey.user_id == actor.user_id,
                                                               IdempotencyKey.key == idempotency_key))
            req_id = req.id
            db.commit()
            raise ApiError(403, "APPROVAL_REQUIRED", "This renewal requires manager approval before posting",
                           rule_id="FR-REN-004", extra={"approval_request_id": str(req_id), "reasons": elig["approval_required"]})
    payments_svc.check_method(db, method, reference)
    terms = ledger.current_terms(db, c)
    prm, product = _new_base(db, c, terms)
    base = products.terms_for_start(db, prm, c.branch_id, as_of, Decimal("1"))
    hol, nww = products.calendar(db, c.branch_id)
    et, st = ledger.engine_terms(terms), ledger.state(db, c, terms)
    try:
        rq = E.renewal_quote(et, st, as_of, principal_reduction=principal_reduction, capitalise=capitalise,
                             capitalisation_permitted=bool(settings_svc.get(db, "calc.capitalisation_permitted", False)),
                             cash=(method == "CASH"), new_terms=base, holidays=hol, non_working_weekdays=nww)
    except E.CalculationError as exc:
        raise rule(exc.rule_id or "BR-REN-002", str(exc))
    qn = quantum(c.currency)
    payable = rq.cash_payable.quantize(qn) if method == "CASH" else rq.amount.quantize(qn)
    if amount != payable:
        raise rule("BR-REN-002", f"Renewal payment must equal the required amount {payable}", required=str(payable))
    session = cash.open_session_for(db, actor, session_id, c.currency) if method == "CASH" and payable > 0 else None
    ren_id = uuid.uuid4()
    q = rq.quote
    # 1. post charges to date under the current term version
    if q.interest.amount > 0:
        ledger.post_charge(db, c, terms.id, "INTEREST", q.interest.amount, as_of, "RENEWAL", ren_id, actor.user_id,
                           period_from=q.interest.period_from, period_to=q.interest.period_to, detail=q.interest.detail)
    if q.overdue.amount > 0:
        ledger.post_charge(db, c, terms.id, "OVERDUE", q.overdue.amount, as_of, "RENEWAL", ren_id, actor.user_id,
                           period_from=q.overdue.period_from, period_to=q.overdue.period_to, detail=q.overdue.detail)
    for f, a in rq.renewal_fees:
        if a > 0:
            ledger.post_charge(db, c, terms.id, "FEE", a, as_of, "RENEWAL", ren_id, actor.user_id, fee_code=f.fee_code)
    if rq.capitalised_interest > 0:   # M5 only when approved policy permits (BR-INT-004)
        ledger.post_charge(db, c, terms.id, "INTEREST", -rq.capitalised_interest, as_of, "RENEWAL", ren_id, actor.user_id,
                           detail={"capitalised": True})
        ledger.post_charge(db, c, terms.id, "PRINCIPAL", rq.capitalised_interest, as_of, "RENEWAL", ren_id, actor.user_id,
                           detail={"capitalised_interest": True})
    db.flush()
    # 2. payment and allocations to exactly the required components
    payment = None
    if payable > 0:
        payment = Payment(branch_id=c.branch_id, receipt_number=next_number(db, c.branch_id, "receipt", as_of),
                          contract_id=c.id, payment_type="RENEWAL", amount=amount, cash_rounding=rq.cash_rounding_adjustment if method == "CASH" else ZERO,
                          currency=c.currency, method=method, external_reference=reference, business_date=as_of,
                          cashier_session_id=session.id if session else None, idempotency_key=idempotency_key,
                          terms_id=terms.id, interest_paid_to_before=c.interest_paid_to,
                          overdue_charged_to_before=c.overdue_charged_to, status_before=c.status, recorded_by=actor.user_id,
                          interest_paid_to_after=as_of, overdue_charged_to_after=None,
                          balances_after=_balances_after(rq))
        db.add(payment)
        db.flush()
        allocs = dict(rq.required)
        fee_total = sum((a for _, a in rq.renewal_fees), ZERO)
        if fee_total:
            allocs["FEE"] = allocs.get("FEE", ZERO) + fee_total
        if principal_reduction:
            allocs["PRINCIPAL"] = principal_reduction
        if method == "CASH" and rq.cash_rounding_adjustment:
            ledger.post_charge(db, c, terms.id, "CASH_ROUNDING", rq.cash_rounding_adjustment, as_of, "PAYMENT", payment.id,
                               actor.user_id, detail={"unit": prm.get("cash_rounding_unit")})
            allocs["CASH_ROUNDING"] = rq.cash_rounding_adjustment
        for comp, amt in allocs.items():
            if amt != 0:
                db.add(PaymentAllocation(payment_id=payment.id, contract_id=c.id, component=comp, amount=amt))
        db.flush()
        if session is not None:
            payments_svc._cash_movements(db, actor, session, payment, allocs, c)
    # 3. new term version (insert-only; previous versions stay read-only — FR-REN-006)
    new_t = products.terms_from_params(prm, start=rq.new_start_date, accrual_start=as_of, maturity=rq.new_maturity_date,
                                       grace_end_date=rq.new_grace_end_date, principal=rq.new_principal)
    new_row = contracts_svc.new_terms_row(db, actor, c, product, prm, new_t, terms.version_no + 1, "RENEWAL")
    previous_maturity = terms.maturity_date
    c.renewal_count += 1
    base_ticket = c.ticket_number.rsplit("-R", 1)[0]
    c.ticket_number = f"{base_ticket}-R{c.renewal_count}"
    ren = ContractRenewal(id=ren_id, contract_id=c.id, renewal_no=c.renewal_count, renewal_date=as_of,
                          previous_terms_id=terms.id, new_terms_id=new_row.id, payment_id=payment.id if payment else None,
                          previous_maturity=previous_maturity, new_maturity=rq.new_maturity_date, amount_paid=amount,
                          principal_reduction=principal_reduction, capitalised_interest=rq.capitalised_interest,
                          ticket_number=c.ticket_number, approval_request_id=approval.id if approval else None,
                          performed_by=actor.user_id)
    db.add(ren)
    c.current_terms_id, c.maturity_date, c.grace_end_date = new_row.id, rq.new_maturity_date, rq.new_grace_end_date
    c.interest_paid_to, c.overdue_charged_to = as_of, None
    c.row_version += 1
    db.flush()
    jobs.enqueue(db, "documents.renewal", {"renewal_id": str(ren.id), "user_id": str(actor.user_id)}, f"docs:renewal:{ren.id}")
    audit(db, actor, "renewal.post", entity_type="contract", entity_id=c.id, contract_id=c.id, amount=amount,
          approval_request_id=approval.id if approval else None,
          after={"renewal_no": c.renewal_count, "ticket": c.ticket_number, "previous_maturity": previous_maturity,
                 "new_maturity": rq.new_maturity_date, "new_principal": rq.new_principal,
                 "principal_reduction": principal_reduction, "capitalised": rq.capitalised_interest,
                 "terms_version": new_row.version_no})
    return {"renewal_id": str(ren.id), "renewal_no": ren.renewal_no, "ticket_number": c.ticket_number,
            "receipt_number": payment.receipt_number if payment else None, "payment_id": str(payment.id) if payment else None,
            "new_maturity_date": rq.new_maturity_date.isoformat(), "previous_maturity": previous_maturity.isoformat(),
            "new_principal": str(rq.new_principal.quantize(qn)), "terms_version": new_row.version_no,
            "amount": str(amount)}


def history(db: Session, actor: Actor, contract_id: uuid.UUID) -> list[dict]:
    from app.models.auth import User
    c = contracts_svc.get(db, actor, contract_id)
    users = dict(db.execute(select(User.id, User.display_name)).all())
    return [{"id": str(r.id), "renewal_no": r.renewal_no, "renewal_date": r.renewal_date.isoformat(),
             "previous_maturity": r.previous_maturity.isoformat(), "new_maturity": r.new_maturity.isoformat(),
             "amount_paid": str(r.amount_paid), "principal_reduction": str(r.principal_reduction),
             "capitalised_interest": str(r.capitalised_interest), "ticket_number": r.ticket_number,
             "performed_by": users.get(r.performed_by), "approval_request_id": str(r.approval_request_id) if r.approval_request_id else None,
             "reversed": r.reversed_at is not None}
            for r in db.execute(select(ContractRenewal).where(ContractRenewal.contract_id == c.id)
                                .order_by(ContractRenewal.renewal_no)).scalars()]


approvals.register("RENEWAL_EXCEPTION", lambda db, actor, req: {"approved": True}, link=lambda r: f"/renewals?contract={r.entity_id}")
