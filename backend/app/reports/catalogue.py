"""Report catalogue RPT-01…RPT-16 (SRS §4.13.1). Every figure comes from posted ledger records or the single
calculation engine (NFR-FIN-003). Each report enforces its permission server-side (FR-RPT-001)."""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.calc import engine as E
from app.core.context import Actor
from app.core.errors import ApiError
from app.core.money import ZERO
from app.models.auth import ApprovalRequest, AuditLog, User
from app.models.cash import CashierSession, CashMovement, CashReconciliation, CashTransfer
from app.models.config import CashDrawer, ItemCategory, LoanProduct, StorageLocation
from app.models.contracts import (ContractItem, ContractRenewal, ContractTerms, DisposalProceeds, ForfeitureReview,
                                  ItemDisposal, ItemRelease, LoanCharge, PawnContract, Payment, PaymentAllocation,
                                  PaymentReversal, Refund)
from app.models.customers import ContactLog, Customer
from app.models.items import PawnItem
from app.services import ledger

D = Decimal


def _d(v, default=None):
    if v in (None, ""):
        return default
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def _range(f, actor):
    return _d(f.get("date_from"), actor.business_date), _d(f.get("date_to"), actor.business_date)


def _ts(d0, d1):
    return datetime.combine(d0, time.min, timezone.utc), datetime.combine(d1 + timedelta(days=1), time.min, timezone.utc)


def _users(db):
    return dict(db.execute(select(User.id, User.display_name)).all())


def _totals(rows, cols, keys):
    out = {}
    for k in keys:
        by = {}
        for r in rows:
            cur = r.get("currency", "")
            by[cur] = by.get(cur, ZERO) + D(str(r[k] or 0))
        out[k] = {c: str(v) for c, v in by.items()}
    return out


def _active(db, actor):
    return db.execute(select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids),
                                                 PawnContract.status.in_(("ACTIVE", "FORFEITURE_REVIEW"))))


def _quote(db, c, as_of):
    t = ledger.current_terms(db, c)
    if as_of < t.accrual_start_date:
        as_of = t.accrual_start_date
    return E.quote(ledger.engine_terms(t), ledger.state(db, c, t), max(as_of, c.interest_paid_to or as_of))


# --------------------------------------------------------------------------------------------- reports


def rpt01(db, actor, f):
    as_of = _d(f.get("as_of"), actor.business_date)
    rows = []
    for c in _active(db, actor).scalars():
        if f.get("product_id") and str(c.loan_product_id) != f["product_id"]:
            continue
        q = _quote(db, c, as_of)
        cu = db.get(Customer, c.customer_id)
        rows.append({"contract": c.contract_number, "customer": cu.full_name_en, "currency": c.currency,
                     "start": ledger.current_terms(db, c).start_date.isoformat(), "maturity": c.maturity_date.isoformat(),
                     "principal": str(q.principal), "accrued_interest": str(q.interest_posted + q.interest_accrued),
                     "payoff": str(q.payoff), "condition": q.condition})
    return ["contract", "customer", "currency", "start", "maturity", "principal", "accrued_interest", "payoff", "condition"], \
        rows, _totals(rows, None, ["principal", "accrued_interest", "payoff"])


def principal_as_of(db, contract_id, as_of) -> Decimal:
    ch = db.execute(select(func.coalesce(func.sum(LoanCharge.amount), 0)).where(
        LoanCharge.contract_id == contract_id, LoanCharge.component == "PRINCIPAL", LoanCharge.status == "ACTIVE",
        LoanCharge.business_date <= as_of)).scalar()
    wo = db.execute(select(func.coalesce(func.sum(LoanCharge.amount), 0)).where(
        LoanCharge.contract_id == contract_id, LoanCharge.component == "WRITE_OFF", LoanCharge.fee_code == "PRINCIPAL",
        LoanCharge.status == "ACTIVE", LoanCharge.business_date <= as_of)).scalar()
    al = db.execute(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).join(Payment).where(
        PaymentAllocation.contract_id == contract_id, PaymentAllocation.component == "PRINCIPAL",
        PaymentAllocation.status == "ACTIVE", Payment.business_date <= as_of)).scalar()
    return D(ch) + D(wo) - D(al)


def principal_as_of_many(db, contract_ids, as_of) -> dict:
    """principal_as_of for many contracts in three grouped queries (NFR-PERF-005); same figures."""
    if not contract_ids:
        return {}
    out = {cid: D(0) for cid in contract_ids}
    for cid, v in db.execute(select(LoanCharge.contract_id, func.sum(LoanCharge.amount)).where(
            LoanCharge.contract_id.in_(contract_ids), LoanCharge.status == "ACTIVE", LoanCharge.business_date <= as_of,
            or_(LoanCharge.component == "PRINCIPAL", and_(LoanCharge.component == "WRITE_OFF", LoanCharge.fee_code == "PRINCIPAL")))
            .group_by(LoanCharge.contract_id)).all():
        out[cid] += D(v)
    for cid, v in db.execute(select(PaymentAllocation.contract_id, func.sum(PaymentAllocation.amount)).join(Payment).where(
            PaymentAllocation.contract_id.in_(contract_ids), PaymentAllocation.component == "PRINCIPAL",
            PaymentAllocation.status == "ACTIVE", Payment.business_date <= as_of).group_by(PaymentAllocation.contract_id)).all():
        out[cid] -= D(v)
    return out


def rpt02(db, actor, f):
    as_of = _d(f.get("as_of"), actor.business_date)
    rows = []
    q = select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids), PawnContract.activated_at.is_not(None),
                                   PawnContract.status != "CANCELLED")
    contracts = db.execute(q).scalars().all()
    ids = [c.id for c in contracts]
    principal = principal_as_of_many(db, ids, as_of)
    forfeited = {r.contract_id: r for r in db.execute(select(ForfeitureReview).where(
        ForfeitureReview.contract_id.in_([c.id for c in contracts if c.status == "FORFEITED"] or [None]),
        ForfeitureReview.status == "APPROVED")).scalars()}
    terms = {}
    for t in db.execute(select(ContractTerms).where(ContractTerms.contract_id.in_(ids or [None]), ContractTerms.effective_from <= as_of)
                        .order_by(ContractTerms.contract_id, ContractTerms.version_no.desc())).scalars():
        terms.setdefault(t.contract_id, t)                       # latest version in force on as_of
    for c in contracts:
        if c.status == "FORFEITED":
            rev = forfeited.get(c.id)
            if rev and rev.decided_at.date() <= as_of:
                continue
        p = principal[c.id]
        if p <= 0:
            continue
        t = terms.get(c.id)
        if t is None:
            continue
        past = (as_of - t.maturity_date).days
        bucket = "current" if past <= 0 else "1-30" if past <= 30 else "31-60" if past <= 60 else "61-90" if past <= 90 else ">90"
        rows.append({"contract": c.contract_number, "currency": c.currency, "principal_outstanding": str(p),
                     "days_since_start": (as_of - t.start_date).days, "days_past_maturity": max(0, past), "bucket": bucket})
    return ["contract", "currency", "principal_outstanding", "days_since_start", "days_past_maturity", "bucket"], rows, \
        _totals(rows, None, ["principal_outstanding"])


def rpt03(db, actor, f):
    if not f.get("customer_id"):
        raise ApiError(422, "VALIDATION_ERROR", "customer_id filter is required")
    if not actor.can("customer.view"):
        raise ApiError(403, "PERMISSION_DENIED", "RPT-03 requires customer.view")
    ids = [c.id for c in db.execute(select(PawnContract).where(PawnContract.customer_id == f["customer_id"],
                                                               PawnContract.branch_id.in_(actor.branch_ids))).scalars()]
    num = {c.id: c.contract_number or c.draft_number for c in db.execute(select(PawnContract).where(PawnContract.id.in_(ids or [None]))).scalars()}
    ev = []
    starts = dict(db.execute(select(ContractTerms.contract_id, ContractTerms.start_date).where(
        ContractTerms.contract_id.in_(ids or [None]), ContractTerms.version_no == 1)).all())
    for c in db.execute(select(PawnContract).where(PawnContract.id.in_(ids or [None]))).scalars():
        if c.activated_at:
            ev.append({"date": (starts.get(c.id) or c.activated_at.date()).isoformat(), "contract": num[c.id], "event": "Disbursement",
                       "currency": c.currency, "amount": str(c.requested_principal)})
    for p in db.execute(select(Payment).where(Payment.contract_id.in_(ids or [None]), Payment.payment_type != "ORIGINATION_DEDUCTION")).scalars():
        ev.append({"date": p.business_date.isoformat(), "contract": num[p.contract_id],
                   "event": f"{p.payment_type.title()} {p.receipt_number}{' (reversed)' if p.status == 'REVERSED' else ''}",
                   "currency": p.currency, "amount": str(p.amount)})
    for r in db.execute(select(ItemRelease).where(ItemRelease.contract_id.in_(ids or [None]))).scalars():
        ev.append({"date": r.business_date.isoformat(), "contract": num[r.contract_id], "event": f"Release {r.release_number}",
                   "currency": "", "amount": "0"})
    ev.sort(key=lambda x: x["date"])
    return ["date", "contract", "event", "currency", "amount"], ev, {}


def rpt04(db, actor, f):
    d0, d1 = _range(f, actor)
    users = _users(db)
    rows = []
    # disbursement business date = start of the original term version (the clock time can fall after a cut-off)
    q = select(PawnContract, ContractTerms.start_date).join(ContractTerms, and_(ContractTerms.contract_id == PawnContract.id,
                                                                                ContractTerms.version_no == 1)).where(
        PawnContract.branch_id.in_(actor.branch_ids), PawnContract.activated_at.is_not(None),
        ContractTerms.start_date >= d0, ContractTerms.start_date <= d1)
    if f.get("method"):
        q = q.where(PawnContract.disbursement_method == f["method"])
    if f.get("cashier_id"):
        q = q.where(PawnContract.activated_by == f["cashier_id"])
    for c, bdate in db.execute(q.order_by(ContractTerms.start_date, PawnContract.activated_at)).all():
        rows.append({"date": bdate.isoformat(), "contract": c.contract_number, "currency": c.currency,
                     "principal": str(c.requested_principal), "fees_deducted": str(c.requested_principal - c.net_disbursed),
                     "net_disbursed": str(c.net_disbursed), "method": c.disbursement_method, "cashier": users.get(c.activated_by)})
    return ["date", "contract", "currency", "principal", "fees_deducted", "net_disbursed", "method", "cashier"], rows, \
        _totals(rows, None, ["principal", "fees_deducted", "net_disbursed"])


def rpt05(db, actor, f):
    d0, d1 = _range(f, actor)
    users = _users(db)
    rows = []
    q = select(Payment).where(Payment.branch_id.in_(actor.branch_ids), Payment.business_date >= d0,
                              Payment.business_date <= d1, Payment.payment_type != "ORIGINATION_DEDUCTION")
    if f.get("method"):
        q = q.where(Payment.method == f["method"])
    if f.get("cashier_id"):
        q = q.where(Payment.recorded_by == f["cashier_id"])
    pays = db.execute(q.order_by(Payment.received_at)).scalars().all()
    alloc = {}
    for pid, comp, v in db.execute(select(PaymentAllocation.payment_id, PaymentAllocation.component, func.sum(PaymentAllocation.amount))
                                   .where(PaymentAllocation.payment_id.in_([p.id for p in pays] or [None]))
                                   .group_by(PaymentAllocation.payment_id, PaymentAllocation.component)).all():
        alloc.setdefault(pid, {})[comp] = D(v)
    nums = dict(db.execute(select(PawnContract.id, PawnContract.contract_number).where(
        PawnContract.id.in_({p.contract_id for p in pays} or {None}))).all())
    for p in pays:
        a = alloc.get(p.id, {})
        c = type("C", (), {"contract_number": nums.get(p.contract_id)})
        rows.append({"date": p.business_date.isoformat(), "receipt": p.receipt_number, "contract": c.contract_number,
                     "type": p.payment_type, "currency": p.currency, "amount": str(p.amount),
                     "fees": str(a.get("FEE", 0)), "overdue": str(a.get("OVERDUE", 0)), "interest": str(a.get("INTEREST", 0)),
                     "principal": str(a.get("PRINCIPAL", 0)), "method": p.method, "status": p.status,
                     "cashier": users.get(p.recorded_by)})
    # reversed payments shown and netted in the reversal period (RPT-05 formula)
    for rv, p in db.execute(select(PaymentReversal, Payment).join(Payment, Payment.id == PaymentReversal.payment_id).where(
            Payment.branch_id.in_(actor.branch_ids), PaymentReversal.business_date >= d0, PaymentReversal.business_date <= d1)).all():
        a = {k: D(v) for k, v in db.execute(select(PaymentAllocation.component, func.sum(PaymentAllocation.amount))
                                            .where(PaymentAllocation.payment_id == p.id).group_by(PaymentAllocation.component)).all()}
        rows.append({"date": rv.business_date.isoformat(), "receipt": f"{p.receipt_number} reversal",
                     "contract": db.get(PawnContract, p.contract_id).contract_number, "type": "REVERSAL", "currency": p.currency,
                     "amount": str(-p.amount), "fees": str(-a.get("FEE", ZERO)), "overdue": str(-a.get("OVERDUE", ZERO)),
                     "interest": str(-a.get("INTEREST", ZERO)), "principal": str(-a.get("PRINCIPAL", ZERO)), "method": p.method,
                     "status": "REVERSAL", "cashier": users.get(rv.reversed_by)})
    rows.sort(key=lambda r: r["date"])
    return ["date", "receipt", "contract", "type", "currency", "amount", "fees", "overdue", "interest", "principal",
            "method", "status", "cashier"], rows, _totals(rows, None, ["amount", "fees", "overdue", "interest", "principal"])


def income(db, actor, d0, d1, product_id=None):
    """RPT-06 / FR-FIN-003: cash-basis income net of reversals; excludes principal."""
    def alloc_sum(extra):
        q = (select(Payment.currency, PaymentAllocation.component, func.sum(PaymentAllocation.amount))
             .join(Payment, Payment.id == PaymentAllocation.payment_id).join(PawnContract, PawnContract.id == Payment.contract_id)
             .where(Payment.branch_id.in_(actor.branch_ids), PaymentAllocation.component.in_(("INTEREST", "FEE", "OVERDUE", "CASH_ROUNDING")))
             .where(*extra).group_by(Payment.currency, PaymentAllocation.component))
        if product_id:
            q = q.where(PawnContract.loan_product_id == product_id)
        return db.execute(q).all()
    received = alloc_sum([Payment.business_date >= d0, Payment.business_date <= d1])
    reversed_ = db.execute(select(Payment.currency, PaymentAllocation.component, func.sum(PaymentAllocation.amount))
                           .join(Payment, Payment.id == PaymentAllocation.payment_id)
                           .join(PaymentReversal, PaymentReversal.payment_id == Payment.id)
                           .where(Payment.branch_id.in_(actor.branch_ids), PaymentReversal.business_date >= d0,
                                  PaymentReversal.business_date <= d1,
                                  PaymentAllocation.component.in_(("INTEREST", "FEE", "OVERDUE", "CASH_ROUNDING")))
                           .group_by(Payment.currency, PaymentAllocation.component)).all()
    out = {}
    for cur, comp, amt in received:
        out.setdefault(cur, {"INTEREST": ZERO, "FEE": ZERO, "OVERDUE": ZERO, "CASH_ROUNDING": ZERO, "REVERSED": ZERO})[comp] += D(amt)
    for cur, comp, amt in reversed_:
        out.setdefault(cur, {"INTEREST": ZERO, "FEE": ZERO, "OVERDUE": ZERO, "CASH_ROUNDING": ZERO, "REVERSED": ZERO})["REVERSED"] += D(amt)
    return out


def rpt06(db, actor, f):
    d0, d1 = _range(f, actor)
    rows = []
    for cur, v in income(db, actor, d0, d1, f.get("product_id")).items():
        total = v["INTEREST"] + v["FEE"] + v["OVERDUE"] - v["REVERSED"]
        rows.append({"currency": cur, "interest": str(v["INTEREST"]), "fees": str(v["FEE"]), "overdue": str(v["OVERDUE"]),
                     "reversed_income": str(v["REVERSED"]), "net_income": str(total), "cash_rounding": str(v["CASH_ROUNDING"])})
    return ["currency", "interest", "fees", "overdue", "reversed_income", "net_income", "cash_rounding"], rows, {}


def rpt07(db, actor, f):
    days = int(f.get("window", 7))
    today = actor.business_date
    from app.services import customers as cs
    from app.services import renewals
    rows = []
    for c in db.execute(select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids), PawnContract.status.in_(("ACTIVE", "FORFEITURE_REVIEW")),
                                                   PawnContract.maturity_date >= today, PawnContract.maturity_date <= today + timedelta(days=days))
                        .order_by(PawnContract.maturity_date)).scalars():
        q = _quote(db, c, c.maturity_date)
        cu = db.get(Customer, c.customer_id)
        el = renewals.eligibility(db, actor, c, c.maturity_date)
        rows.append({"contract": c.contract_number, "customer": cu.full_name_en, "phone": cs.primary_phone(db, cu.id),
                     "maturity": c.maturity_date.isoformat(), "currency": c.currency, "payoff_at_maturity": str(q.payoff),
                     "renewal_eligible": "Yes" if el["eligible"] and not el["approval_required"] else
                     ("Approval" if el["eligible"] else "No")})
    return ["contract", "customer", "phone", "maturity", "currency", "payoff_at_maturity", "renewal_eligible"], rows, \
        _totals(rows, None, ["payoff_at_maturity"])


def rpt08(db, actor, f):
    as_of = _d(f.get("as_of"), actor.business_date)
    from app.services import collections, settings as ss
    policy = ss.get(db, "forfeiture.policy")
    rows = []
    for c in db.execute(select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids), PawnContract.status.in_(("ACTIVE", "FORFEITURE_REVIEW")),
                                                   PawnContract.grace_end_date < as_of)).scalars():
        d = (as_of - c.grace_end_date).days
        if f.get("min_days") and d < int(f["min_days"]) or f.get("max_days") and d > int(f["max_days"]):
            continue
        q = _quote(db, c, as_of)
        last = db.execute(select(func.max(ContactLog.contacted_at)).where(ContactLog.contract_id == c.id)).scalar()
        from app.models.contracts import CustomerNotice
        n = db.execute(select(func.count()).where(CustomerNotice.contract_id == c.id)).scalar()
        el = collections.forfeiture_eligibility(db, c, as_of, policy)
        rows.append({"contract": c.contract_number, "grace_end": c.grace_end_date.isoformat(), "days_overdue": d,
                     "currency": c.currency, "payoff": str(q.payoff), "notices_sent": n,
                     "last_contact": last.date().isoformat() if last else None,
                     "forfeiture_eligible": "Yes" if el["eligible"] else "No"})
    return ["contract", "grace_end", "days_overdue", "currency", "payoff", "notices_sent", "last_contact", "forfeiture_eligible"], \
        rows, _totals(rows, None, ["payoff"])


def rpt09(db, actor, f):
    q = select(PawnItem).where(PawnItem.branch_id.in_(actor.branch_ids), PawnItem.current_location_id.is_not(None))
    if f.get("location_id"):
        q = q.where(PawnItem.current_location_id == f["location_id"])
    if f.get("category_id"):
        q = q.where(PawnItem.category_id == f["category_id"])
    if f.get("status"):
        q = q.where(PawnItem.status == f["status"])
    locs = {l.id: l.code for l in db.execute(select(StorageLocation)).scalars()}
    rows = []
    for it in db.execute(q.order_by(PawnItem.item_number)).scalars():
        c = db.execute(select(PawnContract.contract_number).join(ContractItem).where(ContractItem.item_id == it.id,
                                                                                    ContractItem.active.is_(True))).scalar_one_or_none()
        rows.append({"item": it.item_number, "description": it.description[:60], "contract": c, "location": locs.get(it.current_location_id),
                     "status": it.status, "currency": it.currency, "assessed_value": str(it.assessed_value),
                     "intake_date": it.intake_confirmed_at.date().isoformat() if it.intake_confirmed_at else None})
    return ["item", "description", "contract", "location", "status", "currency", "assessed_value", "intake_date"], rows, \
        _totals(rows, None, ["assessed_value"])


def rpt10(db, actor, f):
    d0, d1 = _range(f, actor)
    users = _users(db)
    q = select(ItemRelease).join(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids),
                                                     ItemRelease.business_date >= d0, ItemRelease.business_date <= d1)
    if f.get("exception_only") in (True, "true", "1"):
        q = q.where(ItemRelease.is_exception.is_(True))
    rows = []
    for r in db.execute(q.order_by(ItemRelease.released_at)).scalars():
        c = db.get(PawnContract, r.contract_id)
        items = [it.item_number for ci, it in db.execute(select(ContractItem, PawnItem).join(PawnItem).where(ContractItem.contract_id == c.id)).all()]
        rows.append({"date": r.business_date.isoformat(), "release": r.release_number, "contract": c.contract_number,
                     "items": ", ".join(items), "recipient": r.recipient_name, "custodian": users.get(r.released_by),
                     "exception": "EXCEPTION" if r.is_exception else "", "reversed": "Yes" if r.reversed else ""})
    return ["date", "release", "contract", "items", "recipient", "custodian", "exception", "reversed"], rows, {"count": len(rows)}


def rpt11(db, actor, f):
    d0, d1 = _range(f, actor)
    rows = []
    for d, p, it in db.execute(select(ItemDisposal, DisposalProceeds, PawnItem).join(DisposalProceeds, DisposalProceeds.item_disposal_id == ItemDisposal.id)
                               .join(PawnItem, PawnItem.id == ItemDisposal.item_id).where(PawnItem.branch_id.in_(actor.branch_ids),
                                                                                          ItemDisposal.disposed_at >= d0, ItemDisposal.disposed_at <= d1)).all():
        c = db.execute(select(PawnContract.contract_number).join(ContractItem).where(ContractItem.item_id == it.id)).scalar()
        rows.append({"item": it.item_number, "contract": c, "method": d.method, "currency": p.currency,
                     "outstanding_at_forfeiture": str(p.outstanding_apportioned), "sale_price": str(d.sale_price),
                     "costs": str(d.costs), "proceeds": str(p.amount), "surplus_deficit": str(p.surplus_deficit),
                     "surplus_flag": p.surplus_handling if p.surplus_deficit > 0 else ""})
    return ["item", "contract", "method", "currency", "outstanding_at_forfeiture", "sale_price", "costs", "proceeds",
            "surplus_deficit", "surplus_flag"], rows, _totals(rows, None, ["proceeds", "costs", "surplus_deficit"])


def rpt12(db, actor, f):
    bd = _d(f.get("business_date"), None)
    q = select(CashierSession).where(CashierSession.branch_id.in_(actor.branch_ids))
    if bd:
        q = q.where(CashierSession.business_date == bd)
    if f.get("session_id"):
        q = q.where(CashierSession.id == f["session_id"])
    if f.get("cashier_id"):
        q = q.where(CashierSession.cashier_id == f["cashier_id"])
    if not actor.can("cash.view"):
        q = q.where(CashierSession.cashier_id == actor.user_id)   # CASHIER: own sessions only
    users = _users(db)
    rows = []
    for s in db.execute(q.order_by(CashierSession.opened_at)).scalars():
        mv = db.execute(select(CashMovement.direction, CashMovement.purpose, func.sum(CashMovement.amount))
                        .where(CashMovement.session_id == s.id).group_by(CashMovement.direction, CashMovement.purpose)).all()
        get = lambda d, ps: sum((D(a) for dd, p, a in mv if dd == d and p in ps), ZERO)  # noqa: E731
        receipts = get("IN", ("REPAYMENT_PRINCIPAL", "REPAYMENT_INTEREST", "REPAYMENT_FEE", "REPAYMENT_OVERDUE", "CASH_ROUNDING",
                              "CUSTOMER_CREDIT", "DISPOSAL_PROCEEDS"))
        disb = get("OUT", ("LOAN_DISBURSEMENT",))
        other_out = get("OUT", ("REFUND", "REVERSAL", "CASH_ROUNDING", "EXPENSE"))
        tin, tout = get("IN", ("TRANSFER_IN",)), get("OUT", ("TRANSFER_OUT",))
        expected = s.opening_amount + receipts + tin - disb - other_out - tout
        rec = db.execute(select(CashReconciliation).where(CashReconciliation.session_id == s.id)
                         .order_by(CashReconciliation.sequence.desc())).scalars().first()
        cash_payments = db.execute(select(func.coalesce(func.sum(Payment.amount - Payment.cash_rounding), 0)).where(
            Payment.cashier_session_id == s.id, Payment.method == "CASH")).scalar()
        rows.append({"session": s.session_number, "cashier": users.get(s.cashier_id), "date": s.business_date.isoformat(),
                     "currency": s.currency, "opening": str(s.opening_amount), "receipts": str(receipts),
                     "disbursements": str(disb), "refunds_reversals": str(other_out), "transfers_in": str(tin),
                     "transfers_out": str(tout), "expected": str(expected),
                     "counted": str(rec.counted_amount) if rec else None, "difference": str(rec.difference) if rec else None,
                     "status": s.status, "approval": rec.status if rec else None, "cash_payments_posted": str(D(cash_payments))})
    return ["session", "cashier", "date", "currency", "opening", "receipts", "disbursements", "refunds_reversals",
            "transfers_in", "transfers_out", "expected", "counted", "difference", "status", "approval", "cash_payments_posted"], \
        rows, _totals(rows, None, ["receipts", "disbursements"])


def rpt13(db, actor, f):
    d0, d1 = _range(f, actor)
    t0, t1 = _ts(d0, d1)
    q = select(AuditLog.username, AuditLog.action, AuditLog.outcome, func.count()).where(AuditLog.occurred_at >= t0, AuditLog.occurred_at < t1)
    if f.get("user_id"):
        q = q.where(AuditLog.user_id == f["user_id"])
    if f.get("action"):
        q = q.where(AuditLog.action.like(f"{f['action']}%"))
    rows = [{"user": u, "action": a, "outcome": o, "count": n}
            for u, a, o, n in db.execute(q.group_by(AuditLog.username, AuditLog.action, AuditLog.outcome)
                                         .order_by(AuditLog.username, AuditLog.action)).all()]
    return ["user", "action", "outcome", "count"], rows, {"events": sum(r["count"] for r in rows)}


def rpt14(db, actor, f):
    d0, d1 = _range(f, actor)
    users = _users(db)
    rows = []
    for rv, p in db.execute(select(PaymentReversal, Payment).join(Payment, Payment.id == PaymentReversal.payment_id).where(
            Payment.branch_id.in_(actor.branch_ids), PaymentReversal.business_date >= d0, PaymentReversal.business_date <= d1)).all():
        req = db.get(ApprovalRequest, rv.approval_request_id)
        rows.append({"date": rv.business_date.isoformat(), "type": "REVERSAL", "original_receipt": p.receipt_number,
                     "currency": p.currency, "amount": str(p.amount), "reason": rv.reason,
                     "requester": users.get(req.requested_by), "approver": users.get(req.decided_by)})
    for r in db.execute(select(Refund).where(Refund.branch_id.in_(actor.branch_ids), Refund.status == "COMPLETED")).scalars():
        if r.completed_at and d0 <= r.completed_at.date() <= d1:
            req = db.get(ApprovalRequest, r.approval_request_id) if r.approval_request_id else None
            orig = db.get(Payment, r.source_payment_id).receipt_number if r.source_payment_id else "credit"
            rows.append({"date": r.completed_at.date().isoformat(), "type": "REFUND", "original_receipt": orig,
                         "currency": r.currency, "amount": str(r.amount), "reason": r.reason,
                         "requester": users.get(r.requested_by), "approver": users.get(req.decided_by) if req else None})
    return ["date", "type", "original_receipt", "currency", "amount", "reason", "requester", "approver"], rows, \
        _totals(rows, None, ["amount"])


def rpt15(db, actor, f):
    bd = _d(f.get("business_date"), actor.business_date)
    sub = {"date_from": bd, "date_to": bd}
    lines = []
    _, disb, _ = rpt04(db, actor, sub)
    _, pays, _ = rpt05(db, actor, sub)
    by_cur: dict = {}

    def add(cur, k, v):
        by_cur.setdefault(cur, {})
        by_cur[cur][k] = by_cur[cur].get(k, ZERO) + D(str(v))
    for r in disb:
        add(r["currency"], "contracts_opened", 1)
        add(r["currency"], "disbursed_net", r["net_disbursed"])
    for r in pays:
        for k in ("fees", "overdue", "interest", "principal"):
            add(r["currency"], f"collected_{k}", r[k])
    ren = db.execute(select(func.count()).select_from(ContractRenewal).join(PawnContract).where(
        PawnContract.branch_id.in_(actor.branch_ids), ContractRenewal.renewal_date == bd, ContractRenewal.reversed_at.is_(None))).scalar()
    red = db.execute(select(func.count()).select_from(ItemRelease).join(PawnContract).where(
        PawnContract.branch_id.in_(actor.branch_ids), ItemRelease.business_date == bd, ItemRelease.reversed.is_(False))).scalar()
    t0, t1 = _ts(bd, bd)
    forf = db.execute(select(func.count()).select_from(ForfeitureReview).where(ForfeitureReview.status == "APPROVED",
                                                                               ForfeitureReview.decided_at >= t0, ForfeitureReview.decided_at < t1)).scalar()
    disp = db.execute(select(func.count()).select_from(ItemDisposal).where(ItemDisposal.disposed_at == bd)).scalar()
    for cur, vals in by_cur.items():
        for k, v in vals.items():
            lines.append({"currency": cur, "line": k, "value": str(v)})
    for k, v in (("renewals", ren), ("redemptions", red), ("forfeitures", forf), ("disposals", disp)):
        lines.append({"currency": "", "line": k, "value": str(v)})
    _, sess, _ = rpt12(db, actor, {"business_date": bd})
    for s in sess:
        lines.append({"currency": s["currency"], "line": f"cash_position {s['session']}", "value": s["counted"] or s["expected"]})
    return ["currency", "line", "value"], lines, {}


EXCEPTION_ACTIONS = ("payment.reverse", "item.release", "customer.duplicate_override", "cash.difference.approve",
                     "cash.session.reopen", "item.release.reverse", "fee.waive", "approval.reject")


def rpt16(db, actor, f):
    d0, d1 = _range(f, actor)
    t0, t1 = _ts(d0, d1)
    rows = []
    q = select(AuditLog).where(AuditLog.occurred_at >= t0, AuditLog.occurred_at < t1, AuditLog.action.in_(EXCEPTION_ACTIONS))
    for a in db.execute(q.order_by(AuditLog.occurred_at)).scalars():
        if a.action == "item.release" and not (a.after or {}).get("exception"):
            continue
        appr = db.get(ApprovalRequest, a.approval_request_id) if a.approval_request_id else None
        rows.append({"time": a.occurred_at.isoformat(timespec="seconds"), "event": a.action, "user": a.username,
                     "approver": _users(db).get(appr.decided_by) if appr else None, "reason": a.reason or (appr.reason if appr else None),
                     "amount": str(a.amount) if a.amount is not None else None})
    return ["time", "event", "user", "approver", "reason", "amount"], rows, {"count": len(rows)}


def principal_reconciliation(db, actor, d0, d1) -> list[dict]:
    """FR-FIN-007: opening + disbursements − principal repaid + reversed principal − written off/forfeited = closing."""
    out = []
    contracts = db.execute(select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids),
                                                      PawnContract.activated_at.is_not(None))).scalars().all()
    for cur in sorted({c.currency for c in contracts}):
        cs = [c for c in contracts if c.currency == cur]
        opening = sum((principal_as_of(db, c.id, d0 - timedelta(days=1)) for c in cs), ZERO)
        closing = sum((principal_as_of(db, c.id, d1) for c in cs), ZERO)
        ids = [c.id for c in cs]
        disb = D(db.execute(select(func.coalesce(func.sum(LoanCharge.amount), 0)).where(
            LoanCharge.contract_id.in_(ids), LoanCharge.component == "PRINCIPAL", LoanCharge.status == "ACTIVE",
            LoanCharge.business_date >= d0, LoanCharge.business_date <= d1)).scalar())
        repaid = D(db.execute(select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).join(Payment).where(
            PaymentAllocation.contract_id.in_(ids), PaymentAllocation.component == "PRINCIPAL", PaymentAllocation.status == "ACTIVE",
            Payment.business_date >= d0, Payment.business_date <= d1)).scalar())
        wo = -D(db.execute(select(func.coalesce(func.sum(LoanCharge.amount), 0)).where(
            LoanCharge.contract_id.in_(ids), LoanCharge.component == "WRITE_OFF", LoanCharge.fee_code == "PRINCIPAL",
            LoanCharge.status == "ACTIVE", LoanCharge.business_date >= d0, LoanCharge.business_date <= d1)).scalar())
        computed = opening + disb - repaid - wo
        out.append({"currency": cur, "opening": str(opening), "disbursements": str(disb), "principal_repaid": str(repaid),
                    "written_off": str(wo), "computed_closing": str(computed), "closing": str(closing),
                    "difference": str(closing - computed), "flag": "DIFFERENCE" if closing != computed else ""})
    return out


def rpt_reconciliation(db, actor, f):
    d0, d1 = _range(f, actor)
    return ["currency", "opening", "disbursements", "principal_repaid", "written_off", "computed_closing", "closing",
            "difference", "flag"], principal_reconciliation(db, actor, d0, d1), {}


def expenses_by_currency(db, actor, d0, d1) -> dict:
    from app.models.cash import OperatingExpense
    return {cur: D(v) for cur, v in db.execute(select(OperatingExpense.currency, func.sum(OperatingExpense.amount)).where(
        OperatingExpense.branch_id.in_(actor.branch_ids), OperatingExpense.status == "POSTED",
        OperatingExpense.business_date >= d0, OperatingExpense.business_date <= d1).group_by(OperatingExpense.currency)).all()}


def rpt_expenses(db, actor, f):
    """FR-CSH-006: posted petty-cash operating expenses by category, separate from loan and income movements."""
    from app.models.cash import OperatingExpense
    from app.services import expenses as exp_svc
    d0, d1 = _range(f, actor)
    names = {c["code"]: c["name"] for c in exp_svc.categories(db)}
    users = _users(db)
    q = select(OperatingExpense).where(OperatingExpense.branch_id.in_(actor.branch_ids), OperatingExpense.business_date >= d0,
                                       OperatingExpense.business_date <= d1)
    if f.get("status"):
        q = q.where(OperatingExpense.status == f["status"])
    else:
        q = q.where(OperatingExpense.status == "POSTED")
    if f.get("category"):
        q = q.where(OperatingExpense.category_code == f["category"])
    rows = [{"date": e.business_date.isoformat(), "expense": e.expense_number, "category": names.get(e.category_code, e.category_code),
             "description": e.description, "payee": e.payee, "receipt": e.receipt_reference, "currency": e.currency,
             "amount": str(e.amount), "status": e.status, "recorded_by": users.get(e.recorded_by)}
            for e in db.execute(q.order_by(OperatingExpense.business_date, OperatingExpense.expense_number)).scalars()]
    return ["date", "expense", "category", "description", "payee", "receipt", "currency", "amount", "status", "recorded_by"], \
        rows, _totals(rows, None, ["amount"])


def rpt_operational_income(db, actor, f):
    """FR-FIN-008: labelled operational, not statutory."""
    d0, d1 = _range(f, actor)
    inc = income(db, actor, d0, d1)
    rows = []
    surplus = {cur: D(v) for cur, v in db.execute(select(DisposalProceeds.currency, func.sum(DisposalProceeds.surplus_deficit))
                                                   .join(ItemDisposal).where(ItemDisposal.disposed_at >= d0, ItemDisposal.disposed_at <= d1)
                                                   .group_by(DisposalProceeds.currency)).all()}
    over_short = {}
    for cur, direction, amt in db.execute(select(CashMovement.currency, CashMovement.direction, func.sum(CashMovement.amount))
                                          .where(CashMovement.purpose == "OVER_SHORT", CashMovement.business_date >= d0,
                                                 CashMovement.business_date <= d1).group_by(CashMovement.currency, CashMovement.direction)).all():
        over_short[cur] = over_short.get(cur, ZERO) + (D(amt) if direction == "IN" else -D(amt))
    expenses = expenses_by_currency(db, actor, d0, d1)
    for cur in sorted(set(inc) | set(surplus) | set(over_short) | set(expenses)):
        v = inc.get(cur, {"INTEREST": ZERO, "FEE": ZERO, "OVERDUE": ZERO, "REVERSED": ZERO, "CASH_ROUNDING": ZERO})
        total = v["INTEREST"] + v["FEE"] + v["OVERDUE"] - v["REVERSED"] + surplus.get(cur, ZERO) + over_short.get(cur, ZERO)
        rows.append({"currency": cur, "interest": str(v["INTEREST"]), "fees": str(v["FEE"]), "overdue": str(v["OVERDUE"]),
                     "reversed_income": str(v["REVERSED"]), "disposal_surplus_deficit": str(surplus.get(cur, ZERO)),
                     "cash_over_short": str(over_short.get(cur, ZERO)), "operational_result": str(total),
                     "operating_expenses": str(expenses.get(cur, ZERO)),
                     "result_after_expenses": str(total - expenses.get(cur, ZERO)),
                     "label": "Operational, not statutory"})
    return ["currency", "interest", "fees", "overdue", "reversed_income", "disposal_surplus_deficit", "cash_over_short",
            "operational_result", "operating_expenses", "result_after_expenses", "label"], rows, {}


REPORTS = {
    "RPT-01": ("Active contracts", "report.contracts", ["as_of", "product_id"], rpt01),
    "RPT-02": ("Outstanding principal (ageing)", "report.finance", ["as_of"], rpt02),
    "RPT-03": ("Customer transaction history", "report.contracts", ["customer_id*"], rpt03),
    "RPT-04": ("Daily disbursements", "report.finance", ["date_from", "date_to", "method", "cashier_id"], rpt04),
    "RPT-05": ("Daily repayments", "report.finance", ["date_from", "date_to", "method", "cashier_id"], rpt05),
    "RPT-06": ("Interest and fee income (cash basis)", "report.finance", ["date_from", "date_to", "product_id"], rpt06),
    "RPT-07": ("Upcoming maturity", "report.contracts", ["window"], rpt07),
    "RPT-08": ("Overdue contracts", "report.contracts", ["as_of", "min_days", "max_days"], rpt08),
    "RPT-09": ("Items in custody", "report.custody", ["location_id", "category_id", "status"], rpt09),
    "RPT-10": ("Item releases", "report.custody", ["date_from", "date_to", "exception_only"], rpt10),
    "RPT-11": ("Item disposal results", "report.finance", ["date_from", "date_to"], rpt11),
    "RPT-12": ("Cashier reconciliation", "report.cash", ["business_date", "cashier_id", "session_id"], rpt12),
    "RPT-13": ("User activity", "audit.view", ["date_from", "date_to", "user_id", "action"], rpt13),
    "RPT-14": ("Refunds and reversals", "report.finance", ["date_from", "date_to"], rpt14),
    "RPT-15": ("Daily financial summary", "report.finance", ["business_date"], rpt15),
    "RPT-16": ("Audit exception report", "audit.view", ["date_from", "date_to"], rpt16),
    "FIN-07": ("Principal reconciliation", "report.finance", ["date_from", "date_to"], rpt_reconciliation),
    "FIN-08": ("Operational income summary", "report.finance", ["date_from", "date_to"], rpt_operational_income),
    "FIN-09": ("Operating expenses", "report.finance", ["date_from", "date_to", "category", "status"], rpt_expenses),
}


def catalogue(actor: Actor) -> list[dict]:
    return [{"code": k, "name": v[0], "permission": v[1], "filters": v[2]} for k, v in REPORTS.items() if actor.can(v[1])]


def run(db: Session, actor: Actor, code: str, filters: dict) -> dict:
    if code not in REPORTS:
        raise ApiError(404, "NOT_FOUND", "Unknown report")
    name, perm, _, fn = REPORTS[code]
    if not actor.can(perm):
        raise ApiError(403, "PERMISSION_DENIED", f"{code} requires {perm}")
    try:
        cols, rows, totals = fn(db, actor, filters)
    except (ValueError, TypeError) as exc:
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid filter: {exc}")
    return {"code": code, "name": name, "columns": cols, "rows": rows, "totals": totals, "filters": filters,
            "generated_at": datetime.now(timezone.utc).isoformat(), "generated_by": actor.username,
            "business_date": actor.business_date.isoformat(), "row_count": len(rows)}


def _sort_key(v):
    """Numbers (stored as decimal strings) sort numerically, dates and text as text; empty values sort last."""
    if v is None or v == "":
        return (2, 0, "")
    if isinstance(v, bool):
        return (1, 0, str(v))
    try:
        d = D(str(v))
        if d.is_finite():
            return (0, d, "")
    except ArithmeticError:
        pass
    return (1, 0, str(v).lower())


def sort_rows(rep: dict, sort: str | None, order: str = "asc") -> dict:
    """FR-RPT-002: server-side sorting by any report column (stable; ties keep the report's own order)."""
    if not sort:
        return rep
    if sort not in rep["columns"]:
        raise ApiError(422, "VALIDATION_ERROR", f"Cannot sort {rep['code']} by {sort}",
                       errors=[{"field": "sort", "message": f"One of: {', '.join(rep['columns'])}"}])
    rows = [r for r in rep["rows"] if r.get(sort) not in (None, "")]
    empty = [r for r in rep["rows"] if r.get(sort) in (None, "")]
    rows.sort(key=lambda r: _sort_key(r.get(sort)), reverse=(order == "desc"))
    return {**rep, "rows": rows + empty, "sort": sort, "order": order}


def page_rows(rep: dict, page: int, page_size: int) -> dict:
    """FR-RPT-002: one page of rows; row_count and totals still describe the whole result."""
    pages = max(1, -(-rep["row_count"] // page_size))
    if page > pages:
        page = pages
    start = (page - 1) * page_size
    return {**rep, "rows": rep["rows"][start:start + page_size], "page": page, "page_size": page_size, "pages": pages}

