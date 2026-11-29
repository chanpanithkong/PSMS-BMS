"""Role dashboards (FR-RPT-005, SRS §4.13.2). Each indicator carries its definition and as-of time; values come
from the same functions as the reports (TST-090)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.context import Actor
from app.core.money import ZERO
from app.core.permissions import APPROVAL_PERMISSION
from app.models.auth import ApprovalRequest
from app.models.cash import CashierSession, CashReconciliation
from app.models.contracts import ContractRenewal, ItemRelease, PawnContract, Payment
from app.models.customers import Customer
from app.models.items import ItemIncident, PawnItem, StockCount
from app.reports import catalogue
from app.services import cash as cash_svc


def _ind(key, label, value, definition, roles=None, href=None, tone=None):
    return {"key": key, "label": label, "value": value, "definition": definition, "href": href, "tone": tone}


def _by_cur(rows, field):
    out = {}
    for r in rows:
        out[r["currency"]] = str(Decimal(out.get(r["currency"], "0")) + Decimal(str(r[field] or 0)))
    return out


def build(db: Session, actor: Actor) -> dict:
    today = actor.business_date
    b = actor.branch_ids
    ind, sections = [], {}
    count = lambda q: db.execute(select(func.count()).select_from(q.subquery())).scalar()  # noqa: E731
    active_q = select(PawnContract.id).where(PawnContract.branch_id.in_(b), PawnContract.status.in_(("ACTIVE", "FORFEITURE_REVIEW")))
    if actor.can("contract.view"):
        ind.append(_ind("active_contracts", "Active contracts", count(active_q), "Contracts with status Active as of today",
                        href="/contracts?status=ACTIVE"))
        ind.append(_ind("maturing_7", "Maturing in 7 days", count(active_q.where(PawnContract.maturity_date >= today,
                                                                                  PawnContract.maturity_date <= today + timedelta(days=7))),
                        "RPT-07 count, window 7 days", href="/collections/maturing", tone="warning"))
        ind.append(_ind("in_grace", "In grace", count(active_q.where(PawnContract.maturity_date < today,
                                                                     PawnContract.grace_end_date >= today)),
                        "Past maturity, on or before grace end (FR-MAT-002)", href="/contracts?condition=IN_GRACE", tone="warning"))
        ind.append(_ind("overdue", "Overdue", count(active_q.where(PawnContract.grace_end_date < today)),
                        "Past grace end (FR-MAT-002)", href="/collections/overdue", tone="danger"))
        ind.append(_ind("forfeiture_review", "In forfeiture review", count(select(PawnContract.id).where(
            PawnContract.branch_id.in_(b), PawnContract.status == "FORFEITURE_REVIEW")), "Open forfeiture reviews",
            href="/forfeiture"))
    if actor.can("customer.view"):
        ind.append(_ind("customers", "Customers", count(select(Customer.id).where(Customer.branch_id.in_(b))), "Registered customers",
                        href="/customers"))
    if actor.can("item.view"):
        ind.append(_ind("items_custody", "Items in custody", count(select(PawnItem.id).where(
            PawnItem.branch_id.in_(b), PawnItem.current_location_id.is_not(None))), "Items with a current storage location (RPT-09)",
            href="/inventory"))
        ind.append(_ind("pending_intake", "Pending intake", count(select(PawnItem.id).where(
            PawnItem.branch_id.in_(b), PawnItem.status == "IN_CUSTODY", PawnItem.intake_confirmed_at.is_(None))),
            "Activated contracts awaiting custodian intake (FR-INV-001)", href="/inventory/intake", tone="warning"))
        ind.append(_ind("pending_release", "Pending release", count(select(PawnItem.id).where(
            PawnItem.branch_id.in_(b), PawnItem.status == "RELEASE_PENDING")), "Redeemed items awaiting release",
            href="/redemption/release", tone="warning"))
        ind.append(_ind("incidents", "Open incidents", count(select(ItemIncident.id).where(
            ItemIncident.branch_id.in_(b), ItemIncident.status == "OPEN")), "Missing/damaged/other incidents",
            href="/inventory/incidents", tone="danger"))
    if actor.can("report.finance"):
        _, p02, _ = catalogue.rpt02(db, actor, {"as_of": today})
        ind.append(_ind("outstanding_principal", "Outstanding principal", _by_cur(p02, "principal_outstanding"),
                        "RPT-02 total as of today", href="/reports?code=RPT-02"))
        _, p04, _ = catalogue.rpt04(db, actor, {"date_from": today, "date_to": today})
        ind.append(_ind("disbursed_today", "Disbursed today", _by_cur(p04, "net_disbursed"), "RPT-04 total for today (net)",
                        href="/reports?code=RPT-04"))
        _, p05, _ = catalogue.rpt05(db, actor, {"date_from": today, "date_to": today})
        ind.append(_ind("collected_today", "Collected today", _by_cur(p05, "amount"), "RPT-05 total for today, net of reversals",
                        href="/reports?code=RPT-05"))
        sections["collected_by_component"] = {k: _by_cur(p05, k) for k in ("principal", "interest", "fees", "overdue")}
        ind.append(_ind("renewals_today", "Renewals today", db.execute(select(func.count()).select_from(ContractRenewal).join(PawnContract).where(
            PawnContract.branch_id.in_(b), ContractRenewal.renewal_date == today, ContractRenewal.reversed_at.is_(None))).scalar(),
            "Renewals posted today"))
        ind.append(_ind("redemptions_today", "Redemptions today", db.execute(select(func.count()).select_from(ItemRelease).join(PawnContract).where(
            PawnContract.branch_id.in_(b), ItemRelease.business_date == today, ItemRelease.reversed.is_(False))).scalar(),
            "Item releases recorded today"))
        trend = []
        start = today - timedelta(days=6)                    # one ranged run of each report, split by business date
        _, a7, _ = catalogue.rpt04(db, actor, {"date_from": start, "date_to": today})
        _, p7, _ = catalogue.rpt05(db, actor, {"date_from": start, "date_to": today})
        for i in range(6, -1, -1):
            d = (today - timedelta(days=i)).isoformat()
            trend.append({"date": d, "disbursed": _by_cur([r for r in a7 if r["date"] == d], "net_disbursed"),
                          "collected": _by_cur([r for r in p7 if r["date"] == d], "amount")})
        sections["trend"] = trend
    if actor.can("cash.view"):
        sess = db.execute(select(CashierSession).where(CashierSession.branch_id.in_(b),
                                                       CashierSession.status.in_(cash_svc.LIVE_STATES))).scalars().all()
        from app.models.auth import User
        names = dict(db.execute(select(User.id, User.display_name)).all())
        sections["cashiers"] = [{"session": s.session_number, "cashier": names.get(s.cashier_id), "status": s.status,
                                 "currency": s.currency, "expected": str(cash_svc.expected_balance(db, s.id))} for s in sess]
        pos = {}
        for s in sess:
            pos[s.currency] = str(Decimal(pos.get(s.currency, "0")) + cash_svc.expected_balance(db, s.id))
        ind.append(_ind("cash_position", "Cash in open drawers", pos, "Σ expected balance of open sessions", href="/cashier/sessions"))
        diffs = db.execute(select(func.count()).select_from(CashReconciliation).where(CashReconciliation.status == "PENDING_APPROVAL")).scalar()
        ind.append(_ind("cash_differences", "Cash differences pending", diffs, "Reconciliations awaiting manager approval",
                        href="/approvals?type=CASH_DIFFERENCE", tone="danger" if diffs else None))
    my = db.execute(select(CashierSession).where(CashierSession.cashier_id == actor.user_id,
                                                 CashierSession.status.in_(cash_svc.LIVE_STATES))).scalar_one_or_none()
    if actor.can("cash.session.open"):
        if my:
            sections["my_session"] = {"id": str(my.id), "session": my.session_number, "status": my.status,
                                      **cash_svc.summary(db, my)}
            _, rows, _ = catalogue.rpt12(db, actor, {"session_id": str(my.id)})
            sections["my_session"]["detail"] = rows[0] if rows else None
            sections["my_transactions"] = [{"receipt": p.receipt_number, "type": p.payment_type, "amount": str(p.amount),
                                            "method": p.method, "status": p.status, "at": p.received_at.isoformat()}
                                           for p in db.execute(select(Payment).where(Payment.cashier_session_id == my.id)
                                                               .order_by(Payment.received_at.desc()).limit(10)).scalars()]
        else:
            sections["my_session"] = None
    decidable = [t for t, p in APPROVAL_PERMISSION.items() if actor.can(p)]
    if decidable:
        n = db.execute(select(func.count()).where(ApprovalRequest.branch_id.in_(b), ApprovalRequest.status == "PENDING",
                                                  ApprovalRequest.request_type.in_(decidable),
                                                  ApprovalRequest.requested_by != actor.user_id)).scalar()
        ind.append(_ind("pending_approvals", "Pending approvals", n, "Requests you may decide (FR-AUTH-012 AC4)",
                        href="/approvals", tone="warning" if n else None))
    if actor.can("contract.create"):
        ind.append(_ind("drafts", "Draft contracts", count(select(PawnContract.id).where(
            PawnContract.branch_id.in_(b), PawnContract.status == "DRAFT")), "Contracts being prepared", href="/contracts?status=DRAFT"))
        ind.append(_ind("pending_loan_approval", "Awaiting loan approval", count(select(PawnContract.id).where(
            PawnContract.branch_id.in_(b), PawnContract.status == "PENDING_APPROVAL")), "Submitted contracts awaiting approval",
            href="/contracts?status=PENDING_APPROVAL"))
        t0 = datetime.combine(today, datetime.min.time(), timezone.utc)
        ind.append(_ind("prepared_today", "Prepared today", count(select(PawnContract.id).where(
            PawnContract.branch_id.in_(b), PawnContract.created_at >= t0, PawnContract.created_by == actor.user_id)),
            "Contracts you created today"))
    if actor.can("loan.disburse"):
        ind.append(_ind("awaiting_disbursement", "Awaiting disbursement", count(select(PawnContract.id).where(
            PawnContract.branch_id.in_(b), PawnContract.status == "APPROVED")), "Approved contracts ready to disburse",
            href="/contracts?status=APPROVED", tone="warning"))
    if actor.can("custody.count"):
        ind.append(_ind("open_counts", "Open stock counts", count(select(StockCount.id).where(
            StockCount.branch_id.in_(b), StockCount.status.in_(("OPEN", "SUBMITTED")))), "Counts not yet signed off",
            href="/inventory/counts"))
    if actor.can("audit.view"):
        from app.models.auth import AuditLog
        t0 = datetime.combine(today, datetime.min.time(), timezone.utc)
        sections["recent_activity"] = [{"at": a.occurred_at.isoformat(), "user": a.username, "action": a.action,
                                        "entity": a.entity_type, "outcome": a.outcome}
                                       for a in db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(12)).scalars()]
        ind.append(_ind("events_today", "Audit events today", db.execute(select(func.count()).where(AuditLog.occurred_at >= t0)).scalar(),
                        "Audit entries since midnight UTC", href="/audit"))
    if actor.can("payment.view"):
        sections["recent_payments"] = [{"receipt": p.receipt_number, "type": p.payment_type, "amount": str(p.amount),
                                        "currency": p.currency, "method": p.method, "status": p.status, "id": str(p.id)}
                                       for p in db.execute(select(Payment).where(Payment.branch_id.in_(b),
                                                                                 Payment.payment_type != "ORIGINATION_DEDUCTION")
                                                           .order_by(Payment.received_at.desc()).limit(8)).scalars()]
    return {"as_of": datetime.now(timezone.utc).isoformat(), "business_date": today.isoformat(), "roles": actor.roles,
            "indicators": ind, "sections": sections}


def tasks(db: Session, actor: Actor) -> list[dict]:
    out = []
    decidable = [t for t, p in APPROVAL_PERMISSION.items() if actor.can(p)]
    if decidable:
        for r in db.execute(select(ApprovalRequest).where(ApprovalRequest.branch_id.in_(actor.branch_ids),
                                                          ApprovalRequest.status == "PENDING",
                                                          ApprovalRequest.request_type.in_(decidable),
                                                          ApprovalRequest.requested_by != actor.user_id)
                            .order_by(ApprovalRequest.requested_at).limit(20)).scalars():
            out.append({"type": "APPROVAL", "title": r.action, "subtitle": r.request_number, "href": f"/approvals/{r.id}",
                        "at": r.requested_at.isoformat()})
    if actor.can("loan.disburse"):
        for c in db.execute(select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids),
                                                       PawnContract.status == "APPROVED").limit(20)).scalars():
            out.append({"type": "DISBURSE", "title": f"Disburse {c.draft_number}", "subtitle": f"{c.requested_principal} {c.currency}",
                        "href": f"/contracts/{c.id}", "at": (c.approved_at or c.created_at).isoformat()})
    if actor.can("custody.manage"):
        for it in db.execute(select(PawnItem).where(PawnItem.branch_id.in_(actor.branch_ids), PawnItem.status == "IN_CUSTODY",
                                                    PawnItem.intake_confirmed_at.is_(None)).limit(20)).scalars():
            out.append({"type": "INTAKE", "title": f"Confirm intake {it.item_number}", "subtitle": it.description[:60],
                        "href": "/inventory/intake", "at": it.created_at.isoformat()})
    if actor.can("item.release"):
        for c in db.execute(select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids),
                                                       PawnContract.status == "REDEMPTION_PAID").limit(20)).scalars():
            out.append({"type": "RELEASE", "title": f"Release items {c.contract_number}", "subtitle": c.ticket_number,
                        "href": f"/redemption/release?contract={c.id}", "at": c.created_at.isoformat()})
    if actor.can("refund.complete"):
        from app.models.contracts import Refund
        for r in db.execute(select(Refund).where(Refund.branch_id.in_(actor.branch_ids), Refund.status == "APPROVED")).scalars():
            out.append({"type": "REFUND", "title": f"Pay refund {r.refund_number}", "subtitle": f"{r.amount} {r.currency}",
                        "href": "/payments/refunds", "at": r.created_at.isoformat()})
    return out
