"""Contract amendments (FR-CTR-011, BR-CTR-003).

An amendment changes an Active contract only after a CONTRACT_AMENDMENT approval. Financial terms are never edited:
a RATE_CHANGE or GRACE_CHANGE settles interest to the effective date under the current version and inserts a new
term version (reason AMENDMENT). An ITEM_CORRECTION fixes identifying details of a pledged item and keeps before and
after values. Changes that would raise the customer's cost are refused unless policy permits them (FR-CTR-011 AC1).

A new version must not restart charges the customer already bore, so amended versions carry no minimum charge and
rate and grace changes are limited to pro-rata methods (M1, M2) before grace end. Per-period (M3) and flat (M4)
contracts and overdue contracts need a renewal or a payment arrangement instead.
"""
import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.calc import engine as E
from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError, invalid_state, rule
from app.models.auth import ApprovalRequest, User
from app.models.config import LoanProduct
from app.models.contracts import ContractAmendment, ContractItem, ContractTerms, PawnContract
from app.models.items import PawnItem
from app.services import approvals, contracts as contracts_svc, ledger, products
from app.services import settings as settings_svc

TYPES = ("RATE_CHANGE", "GRACE_CHANGE", "ITEM_CORRECTION")
ITEM_FIELDS = ("description", "brand", "model", "serial_number", "identifying_marks")
PRO_RATA_METHODS = ("M1", "M2")


def _validation(field: str, message: str) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", message, errors=[{"field": field, "message": message}])


def _effective(actor: Actor, c: PawnContract, terms: ContractTerms, effective_from: date) -> None:
    if effective_from > actor.business_date:
        raise _validation("effective_from", "Future-dated amendments are not supported; use today's business date or earlier")
    earliest = max(d for d in (terms.accrual_start_date, c.interest_paid_to) if d)
    if effective_from < earliest:
        raise _validation("effective_from", f"The effective date cannot be before {earliest.isoformat()}, "
                                            "the last interest settlement under the current terms")


def _parse_rate(raw) -> Decimal:
    try:
        rate = Decimal(str(raw))
    except (InvalidOperation, TypeError):
        raise _validation("changes.rate", "Rate must be a decimal string, for example 0.025")
    if rate < 0 or rate >= 1:
        raise _validation("changes.rate", "Rate must be at least 0 and below 1 (0.03 = 3%)")
    return rate


def _plan_terms(db: Session, c: PawnContract, terms: ContractTerms, kind: str, changes: dict, effective_from: date,
                as_of: date) -> dict:
    """Validates a term change and simulates it. Returns the new parameters and the cost comparison."""
    if terms.interest_method not in PRO_RATA_METHODS:
        raise rule("FR-CTR-011", f"Rate and grace amendments are available for pro-rata methods (M1, M2) only; this "
                                 f"contract uses {terms.interest_method}. Use a renewal or a payment arrangement.")
    if as_of > terms.grace_end_date:
        raise rule("FR-CTR-011", "The contract is past its grace end; use a renewal or a payment arrangement instead")
    st = ledger.state(db, c, terms)
    if st.overdue_due != 0 or c.overdue_charged_to is not None:
        raise rule("FR-CTR-011", "Overdue charges exist on this contract; amend after they are settled")
    prm = dict(terms.params)
    before = {"rate": str(terms.rate), "grace_days": int(prm["grace_days"]), "grace_end_date": terms.grace_end_date.isoformat()}
    if kind == "RATE_CHANGE":
        rate = _parse_rate(changes.get("rate"))
        if rate == terms.rate:
            raise _validation("changes.rate", "The new rate is the same as the current rate")
        cap = (settings_svc.get(db, "calc.max_rates") or {}).get(terms.interest_method)
        if cap is not None and rate > Decimal(str(cap)):
            raise rule("BR-INT-001", f"Rate {rate} exceeds the configured maximum {cap} for {terms.interest_method}")
        prm["rate"] = str(rate)
    else:
        try:
            grace = int(changes.get("grace_days"))
        except (TypeError, ValueError):
            raise _validation("changes.grace_days", "Grace days must be a whole number")
        if grace < 0 or grace > 365:
            raise _validation("changes.grace_days", "Grace days must be between 0 and 365")
        if grace == int(prm["grace_days"]):
            raise _validation("changes.grace_days", "The new grace period is the same as the current one")
        prm["grace_days"] = grace
    # The amended version continues the same term: no new minimum charge (BR-INT-002 already applied once).
    prm["min_charge_days"] = 0
    grace_end_new = E.grace_end(terms.maturity_date, int(prm["grace_days"]))
    if as_of > grace_end_new:
        raise rule("FR-CTR-011", f"A grace period of {prm['grace_days']} days would make the contract overdue today")
    et_old = ledger.engine_terms(terms)
    acc = E.accrued_interest(et_old, st, effective_from)
    new_accrual_start = max(effective_from, acc.period_to or effective_from)
    et_new = products.terms_from_params(prm, start=terms.start_date, accrual_start=new_accrual_start,
                                        maturity=terms.maturity_date, grace_end_date=grace_end_new,
                                        principal=st.principal)
    # FR-CTR-011 AC1: compare the payoff at the later grace end with and without the amendment.
    horizon = max(terms.grace_end_date, grace_end_new, as_of)
    old_payoff = E.quote(et_old, st, horizon).payoff
    st_new = replace(st, interest_due=st.interest_due + acc.amount, interest_paid_to=new_accrual_start,
                     interest_posted_in_version=Decimal("0"), overdue_posted_in_version=Decimal("0"))
    new_payoff = E.quote(et_new, st_new, horizon).payoff
    after = {"rate": prm["rate"], "grace_days": int(prm["grace_days"]), "grace_end_date": grace_end_new.isoformat(),
             "interest_from": new_accrual_start.isoformat()}
    return {"params": prm, "before": before, "after": after, "accrual": acc, "engine_terms": et_new,
            "cost_check": {"horizon": horizon.isoformat(), "payoff_before": str(old_payoff),
                           "payoff_after": str(new_payoff), "increase": new_payoff > old_payoff}}


def _plan_item(db: Session, c: PawnContract, changes: dict) -> dict:
    try:
        item_id = uuid.UUID(str(changes.get("item_id")))
    except ValueError:
        raise _validation("changes.item_id", "Select a pledged item")
    link = db.get(ContractItem, (c.id, item_id))
    if link is None or not link.active:
        raise _validation("changes.item_id", "The item is not pledged on this contract")
    item = db.get(PawnItem, item_id)
    unknown = set(changes) - set(ITEM_FIELDS) - {"item_id"}
    if unknown:
        raise _validation("changes", f"Only {', '.join(ITEM_FIELDS)} can be corrected")
    before, after = {}, {}
    for f in ITEM_FIELDS:
        if f in changes:
            new = (changes[f] or "").strip() or None
            if f == "description" and not new:
                raise _validation("changes.description", "The description cannot be empty")
            if new != getattr(item, f):
                before[f], after[f] = getattr(item, f), new
    if not after:
        raise _validation("changes", "Nothing would change")
    return {"item": item, "before": {"item_id": str(item.id), "item_number": item.item_number, **before},
            "after": {"item_id": str(item.id), "item_number": item.item_number, **after}}


def request(db: Session, actor: Actor, contract_id: uuid.UUID, kind: str, changes: dict, effective_from: date,
            reason: str) -> tuple[ContractAmendment, ApprovalRequest]:
    if kind not in TYPES:
        raise _validation("type", f"Amendment type must be one of {', '.join(TYPES)}")
    c = contracts_svc.get(db, actor, contract_id, lock=True)
    if c.status != "ACTIVE":
        raise invalid_state(f"Only Active contracts can be amended; this contract is {c.status}")
    terms = ledger.current_terms(db, c)
    if kind == "ITEM_CORRECTION":
        plan = _plan_item(db, c, changes)
        cost = None
    else:
        _effective(actor, c, terms, effective_from)
        plan = _plan_terms(db, c, terms, kind, changes, effective_from, actor.business_date)
        cost = plan["cost_check"]
        if cost["increase"] and not settings_svc.get(db, "contract.amendment_cost_increase_permitted", False):
            raise rule("FR-CTR-011", "This amendment would increase the customer's cost, which policy does not permit "
                                     f"(payoff {cost['payoff_before']} → {cost['payoff_after']} at {cost['horizon']})",
                       cost_check=cost)
    amendment_id = uuid.uuid4()
    summary = {"RATE_CHANGE": f"Rate {plan['before'].get('rate')} → {plan['after'].get('rate')}",
               "GRACE_CHANGE": f"Grace {plan['before'].get('grace_days')} → {plan['after'].get('grace_days')} days",
               "ITEM_CORRECTION": f"Correct item {plan['after'].get('item_number')}"}[kind]
    req = approvals.create(db, actor, "CONTRACT_AMENDMENT", "contract", c.id,
                           f"Amend {c.contract_number}: {summary}", reason,
                           payload={"amendment_id": str(amendment_id), "type": kind, "before": plan["before"],
                                    "after": plan["after"], "effective_from": effective_from.isoformat(),
                                    "terms_version": terms.version_no, "cost_check": cost})
    am = ContractAmendment(id=amendment_id, contract_id=c.id, amendment_type=kind, before=plan["before"],
                           after=plan["after"], effective_from=effective_from, approval_request_id=req.id,
                           status="PENDING", requested_by=actor.user_id)
    db.add(am)
    db.flush()
    audit(db, actor, "contract.amend.request", entity_type="contract", entity_id=c.id, contract_id=c.id,
          approval_request_id=req.id, before=plan["before"], after=plan["after"], reason=reason)
    return am, req


def _execute(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    am = db.execute(select(ContractAmendment).where(ContractAmendment.approval_request_id == req.id)
                    .with_for_update()).scalar_one()
    c = db.execute(select(PawnContract).where(PawnContract.id == am.contract_id).with_for_update()).scalar_one()
    if c.status != "ACTIVE":
        raise invalid_state(f"The contract is now {c.status}; reject this amendment")
    terms = ledger.current_terms(db, c)
    if terms.version_no != req.payload.get("terms_version"):
        raise ApiError(409, "STALE_VERSION", "The contract terms changed after this request (for example a renewal); "
                                             "reject it and request the amendment again")
    result: dict = {"amendment_id": str(am.id), "type": am.amendment_type}
    if am.amendment_type == "ITEM_CORRECTION":
        item = db.execute(select(PawnItem).where(PawnItem.id == uuid.UUID(am.after["item_id"])).with_for_update()).scalar_one()
        for f in ITEM_FIELDS:
            if f in am.after:
                if getattr(item, f) != am.before.get(f):
                    raise ApiError(409, "STALE_VERSION", f"Item {item.item_number} {f} changed after this request; reject it")
                setattr(item, f, am.after[f])
        result["item_number"] = item.item_number
    else:
        _effective(actor, c, terms, am.effective_from)
        changes = {"rate": am.after["rate"]} if am.amendment_type == "RATE_CHANGE" else {"grace_days": am.after["grace_days"]}
        plan = _plan_terms(db, c, terms, am.amendment_type, changes, am.effective_from, actor.business_date)
        if plan["cost_check"]["increase"] and not settings_svc.get(db, "contract.amendment_cost_increase_permitted", False):
            raise rule("FR-CTR-011", "This amendment would now increase the customer's cost; reject it")
        acc = plan["accrual"]
        if acc.amount > 0:   # settle interest to the effective date under the version in force (FR-CALC-001 AC2)
            ledger.post_charge(db, c, terms.id, "INTEREST", acc.amount, actor.business_date, "ADJUSTMENT", am.id,
                               actor.user_id, period_from=acc.period_from, period_to=acc.period_to,
                               detail={**acc.detail, "amendment_id": str(am.id)})
        product = db.get(LoanProduct, terms.product_id)
        new_row = contracts_svc.new_terms_row(db, actor, c, product, plan["params"], plan["engine_terms"],
                                              terms.version_no + 1, "AMENDMENT")
        am.new_terms_id = new_row.id
        c.current_terms_id, c.grace_end_date = new_row.id, new_row.grace_end_date
        c.interest_paid_to = new_row.accrual_start_date
        result.update({"terms_version": new_row.version_no, "interest_settled": str(acc.amount),
                       "interest_from": new_row.accrual_start_date.isoformat()})
    am.status = "APPLIED"
    c.row_version += 1
    db.flush()
    audit(db, actor, "contract.amend", entity_type="contract", entity_id=c.id, contract_id=c.id,
          approval_request_id=req.id, before=am.before, after={**am.after, **result}, reason=req.reason)
    return result


def _reject(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    am = db.execute(select(ContractAmendment).where(ContractAmendment.approval_request_id == req.id)).scalar_one_or_none()
    if am is not None:
        am.status = "CANCELLED" if req.status == "CANCELLED" else "REJECTED"
    return {"amendment": am.status if am else None}


def applied_after(db: Session, contract_id: uuid.UUID, moment) -> ContractAmendment | None:
    """A term amendment applied after `moment` (payment reversal guard)."""
    return db.execute(select(ContractAmendment).join(ApprovalRequest, ApprovalRequest.id == ContractAmendment.approval_request_id)
                      .where(ContractAmendment.contract_id == contract_id, ContractAmendment.status == "APPLIED",
                             ContractAmendment.new_terms_id.is_not(None), ApprovalRequest.executed_at > moment)
                      .limit(1)).scalar_one_or_none()


def history(db: Session, actor: Actor, contract_id: uuid.UUID) -> list[dict]:
    c = contracts_svc.get(db, actor, contract_id)
    rows = db.execute(select(ContractAmendment, ApprovalRequest, User.display_name)
                      .join(ApprovalRequest, ApprovalRequest.id == ContractAmendment.approval_request_id)
                      .join(User, User.id == ContractAmendment.requested_by)
                      .where(ContractAmendment.contract_id == c.id).order_by(ContractAmendment.created_at.desc())).all()
    out = []
    for am, req, requester in rows:
        new_version = db.get(ContractTerms, am.new_terms_id).version_no if am.new_terms_id else None
        out.append({"id": str(am.id), "type": am.amendment_type, "status": am.status, "before": am.before,
                    "after": am.after, "effective_from": am.effective_from.isoformat(), "reason": req.reason,
                    "requested_by": requester, "requested_at": am.created_at.isoformat(),
                    "approval_request_id": str(req.id), "request_number": req.request_number,
                    "decided_at": req.decided_at.isoformat() if req.decided_at else None,
                    "decision_note": req.decision_note, "new_terms_version": new_version})
    return out


approvals.register("CONTRACT_AMENDMENT", _execute, _reject, link=lambda r: f"/contracts/{r.entity_id}")

