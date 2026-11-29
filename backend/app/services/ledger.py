"""Ledger balance derivation (SRS §8.10, FR-PAY-012). Balances are never stored as editable values."""
import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.calc import engine as E
from app.core.money import ZERO
from app.models.contracts import ContractTerms, LoanCharge, PawnContract, PaymentAllocation, Refund
from app.services import products


def component_sums(db: Session, contract_id: uuid.UUID) -> dict[str, Decimal]:
    charges = dict(db.execute(select(LoanCharge.component, func.coalesce(func.sum(LoanCharge.amount), 0))
                              .where(LoanCharge.contract_id == contract_id, LoanCharge.status == "ACTIVE")
                              .group_by(LoanCharge.component)).all())
    allocs = dict(db.execute(select(PaymentAllocation.component, func.coalesce(func.sum(PaymentAllocation.amount), 0))
                             .where(PaymentAllocation.contract_id == contract_id, PaymentAllocation.status == "ACTIVE")
                             .group_by(PaymentAllocation.component)).all())
    g = lambda d, k: Decimal(d.get(k, 0) or 0)  # noqa: E731
    return {
        "PRINCIPAL": g(charges, "PRINCIPAL") - g(allocs, "PRINCIPAL"),
        "INTEREST": g(charges, "INTEREST") - g(allocs, "INTEREST"),
        "FEE": g(charges, "FEE") + g(charges, "WAIVER") - g(allocs, "FEE"),
        "OVERDUE": g(charges, "OVERDUE") - g(allocs, "OVERDUE"),
        "CASH_ROUNDING": g(charges, "CASH_ROUNDING") - g(allocs, "CASH_ROUNDING"),
        "WRITE_OFF": g(charges, "WRITE_OFF"),
        "CREDIT_ALLOCATED": g(allocs, "CREDIT"),
    }


def write_off_by_component(db: Session, contract_id: uuid.UUID) -> dict[str, Decimal]:
    rows = db.execute(select(LoanCharge.fee_code, func.sum(LoanCharge.amount)).where(
        LoanCharge.contract_id == contract_id, LoanCharge.status == "ACTIVE", LoanCharge.component == "WRITE_OFF")
        .group_by(LoanCharge.fee_code)).all()
    return {k or "PRINCIPAL": Decimal(v) for k, v in rows}


def credit_available(db: Session, contract_id: uuid.UUID) -> Decimal:
    allocated = Decimal(db.execute(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
        PaymentAllocation.contract_id == contract_id, PaymentAllocation.component == "CREDIT",
        PaymentAllocation.status == "ACTIVE")).scalar())
    refunded = Decimal(db.execute(select(func.coalesce(func.sum(Refund.amount), 0)).where(
        Refund.contract_id == contract_id, Refund.source == "CREDIT",
        Refund.status.in_(("REQUESTED", "APPROVED", "COMPLETED")))).scalar())
    return allocated - refunded


def current_terms(db: Session, contract: PawnContract) -> ContractTerms:
    return db.get(ContractTerms, contract.current_terms_id)


def engine_terms(t: ContractTerms) -> E.Terms:
    return products.terms_from_params(t.params, start=t.start_date, accrual_start=t.accrual_start_date,
                                      maturity=t.maturity_date, grace_end_date=t.grace_end_date,
                                      principal=t.principal_at_start)


def state(db: Session, contract: PawnContract, terms: ContractTerms | None = None) -> E.LedgerState:
    terms = terms or current_terms(db, contract)
    s = component_sums(db, contract.id)
    wo = write_off_by_component(db, contract.id)
    in_version = dict(db.execute(select(LoanCharge.component, func.coalesce(func.sum(LoanCharge.amount), 0)).where(
        LoanCharge.contract_id == contract.id, LoanCharge.status == "ACTIVE", LoanCharge.terms_id == terms.id,
        LoanCharge.component.in_(("INTEREST", "OVERDUE"))).group_by(LoanCharge.component)).all())
    # write-offs (approved exception release) reduce each component they were posted against
    return E.LedgerState(
        principal=s["PRINCIPAL"] + wo.get("PRINCIPAL", ZERO),
        interest_due=s["INTEREST"] + wo.get("INTEREST", ZERO),
        fees_due=s["FEE"] + wo.get("FEE", ZERO),
        overdue_due=s["OVERDUE"] + wo.get("OVERDUE", ZERO),
        cash_rounding_due=s["CASH_ROUNDING"],
        credit=credit_available(db, contract.id),
        interest_paid_to=contract.interest_paid_to,
        overdue_charged_to=contract.overdue_charged_to,
        interest_posted_in_version=Decimal(in_version.get("INTEREST", 0) or 0),
        overdue_posted_in_version=Decimal(in_version.get("OVERDUE", 0) or 0),
    )


def states_many(db: Session, contracts: list[PawnContract]) -> dict[uuid.UUID, E.LedgerState]:
    """state() for many contracts with grouped queries (NFR-PERF-006: daily integrity check); identical results."""
    ids = [c.id for c in contracts]
    if not ids:
        return {}
    D0 = lambda: defaultdict(lambda: ZERO)  # noqa: E731
    charges, allocs, wo, inv = defaultdict(D0), defaultdict(D0), defaultdict(D0), defaultdict(D0)
    for cid, comp, fee, terms_id, amt in db.execute(
            select(LoanCharge.contract_id, LoanCharge.component, LoanCharge.fee_code, LoanCharge.terms_id, func.sum(LoanCharge.amount))
            .where(LoanCharge.contract_id.in_(ids), LoanCharge.status == "ACTIVE")
            .group_by(LoanCharge.contract_id, LoanCharge.component, LoanCharge.fee_code, LoanCharge.terms_id)).all():
        amt = Decimal(amt or 0)
        charges[cid][comp] += amt
        if comp == "WRITE_OFF":
            wo[cid][fee or "PRINCIPAL"] += amt
        if comp in ("INTEREST", "OVERDUE"):
            inv[(cid, terms_id)][comp] += amt
    for cid, comp, amt in db.execute(select(PaymentAllocation.contract_id, PaymentAllocation.component, func.sum(PaymentAllocation.amount))
                                     .where(PaymentAllocation.contract_id.in_(ids), PaymentAllocation.status == "ACTIVE")
                                     .group_by(PaymentAllocation.contract_id, PaymentAllocation.component)).all():
        allocs[cid][comp] += Decimal(amt or 0)
    refunded = {cid: Decimal(v) for cid, v in db.execute(
        select(Refund.contract_id, func.sum(Refund.amount)).where(
            Refund.contract_id.in_(ids), Refund.source == "CREDIT", Refund.status.in_(("REQUESTED", "APPROVED", "COMPLETED")))
        .group_by(Refund.contract_id)).all()}
    out = {}
    for c in contracts:
        ch, al, w, iv = charges[c.id], allocs[c.id], wo[c.id], inv[(c.id, c.current_terms_id)]
        out[c.id] = E.LedgerState(
            principal=ch["PRINCIPAL"] - al["PRINCIPAL"] + w["PRINCIPAL"],
            interest_due=ch["INTEREST"] - al["INTEREST"] + w["INTEREST"],
            fees_due=ch["FEE"] + ch["WAIVER"] - al["FEE"] + w["FEE"],
            overdue_due=ch["OVERDUE"] - al["OVERDUE"] + w["OVERDUE"],
            cash_rounding_due=ch["CASH_ROUNDING"] - al["CASH_ROUNDING"],
            credit=al["CREDIT"] - refunded.get(c.id, ZERO),
            interest_paid_to=c.interest_paid_to, overdue_charged_to=c.overdue_charged_to,
            interest_posted_in_version=iv["INTEREST"], overdue_posted_in_version=iv["OVERDUE"])
    return out


def outstanding_total(st: E.LedgerState) -> Decimal:
    return st.principal + st.interest_due + st.fees_due + st.overdue_due + st.cash_rounding_due


def post_charge(db: Session, contract: PawnContract, terms_id: uuid.UUID, component: str, amount: Decimal,
                business_date, source_type: str, source_id: uuid.UUID, user_id: uuid.UUID, *, period_from=None,
                period_to=None, fee_code: str | None = None, detail: dict | None = None) -> LoanCharge:
    c = LoanCharge(contract_id=contract.id, component=component, amount=amount, currency=contract.currency,
                   period_from=period_from, period_to=period_to, business_date=business_date, fee_code=fee_code,
                   terms_id=terms_id, calc_detail=detail, source_type=source_type, source_id=source_id,
                   created_by=user_id)
    db.add(c)
    return c
