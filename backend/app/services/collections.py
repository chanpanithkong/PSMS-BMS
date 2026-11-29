"""Maturity, overdue, contact logs, notices, payment arrangements, daily evaluation (FR-MAT-001…009)."""
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.calc import engine as E
from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError, invalid_state, rule
from app.core.numbering import next_number
from app.models.auth import ApprovalRequest, Branch
from app.models.contracts import CustomerNotice, PawnContract, PaymentArrangement, Payment
from app.models.customers import ContactLog
from app.models.system import DailyEvaluation
from app.services import approvals, contracts as contracts_svc, customers as customers_svc, jobs, ledger, notifications
from app.services import settings as settings_svc

ACTIVE_LIKE = contracts_svc.ACTIVE_LIKE


def maturing_query(actor: Actor, days: int):
    today = actor.business_date
    return (select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids), PawnContract.status.in_(ACTIVE_LIKE),
                                       PawnContract.maturity_date >= today,
                                       PawnContract.maturity_date <= today + timedelta(days=days))
            .order_by(PawnContract.maturity_date))


def overdue_query(actor: Actor, min_days: int | None, max_days: int | None, include_grace: bool = False):
    today = actor.business_date
    stmt = select(PawnContract).where(PawnContract.branch_id.in_(actor.branch_ids), PawnContract.status.in_(ACTIVE_LIKE))
    if include_grace:
        stmt = stmt.where(PawnContract.maturity_date < today)
    else:
        stmt = stmt.where(PawnContract.grace_end_date < today)
    if min_days is not None:
        stmt = stmt.where(PawnContract.grace_end_date <= today - timedelta(days=min_days))
    if max_days is not None:
        stmt = stmt.where(PawnContract.grace_end_date >= today - timedelta(days=max_days))
    return stmt.order_by(PawnContract.grace_end_date)


def collection_row(db: Session, actor: Actor, c: PawnContract) -> dict:
    base = contracts_svc.serialize(db, actor, c, with_quote=True)
    last_contact = db.execute(select(ContactLog).where(ContactLog.contract_id == c.id)
                              .order_by(ContactLog.contacted_at.desc()).limit(1)).scalar_one_or_none()
    notices = db.execute(select(CustomerNotice.notice_type, func.count()).where(CustomerNotice.contract_id == c.id)
                         .group_by(CustomerNotice.notice_type)).all()
    base.update({
        "phone": customers_svc.primary_phone(db, c.customer_id),
        "last_contact": {"at": last_contact.contacted_at.isoformat(), "channel": last_contact.channel,
                         "outcome": last_contact.outcome} if last_contact else None,
        "notices": {t: n for t, n in notices},
        "arrangement_until": c.arrangement_until.isoformat() if c.arrangement_until else None,
    })
    return base


def _stamp(actor: Actor) -> datetime:
    """Timestamp on the shop's business date (eligibility periods are measured in business dates)."""
    return datetime.combine(actor.business_date, datetime.now(timezone.utc).time(), timezone.utc)


def log_contact(db: Session, actor: Actor, contract_id: uuid.UUID, channel: str, outcome: str, notes: str | None) -> ContactLog:
    c = contracts_svc.get(db, actor, contract_id)
    log = ContactLog(branch_id=c.branch_id, contract_id=c.id, customer_id=c.customer_id, channel=channel,
                     outcome=outcome, notes=notes, user_id=actor.user_id)
    db.add(log)
    db.flush()
    audit(db, actor, "collections.contact", entity_type="contract", entity_id=c.id, contract_id=c.id,
          after={"channel": channel, "outcome": outcome}, reason=notes)
    return log


def issue_notice(db: Session, actor: Actor, contract_id: uuid.UUID, notice_type: str, delivery_method: str,
                 recipient: str | None, delivered: bool, evidence: str | None, language: str = "en") -> CustomerNotice:
    c = contracts_svc.get(db, actor, contract_id)
    if c.status not in ACTIVE_LIKE:
        raise invalid_state("Notices apply to active contracts")
    n = CustomerNotice(contract_id=c.id, notice_number=next_number(db, c.branch_id, "notice", actor.business_date),
                       notice_type=notice_type, delivery_method=delivery_method, recipient=recipient,
                       issued_at=_stamp(actor), delivered_at=_stamp(actor) if delivered else None, delivery_evidence=evidence,
                       issued_by=actor.user_id)
    db.add(n)
    db.flush()
    jobs.enqueue(db, "documents.notice", {"notice_id": str(n.id), "user_id": str(actor.user_id), "language": language},
                 f"docs:notice:{n.id}")
    audit(db, actor, "notice.issue", entity_type="contract", entity_id=c.id, contract_id=c.id,
          after={"notice_number": n.notice_number, "type": notice_type, "method": delivery_method, "delivered": delivered})
    return n


def record_delivery(db: Session, actor: Actor, notice_id: uuid.UUID, evidence: str) -> CustomerNotice:
    n = db.get(CustomerNotice, notice_id)
    if n is None:
        raise ApiError(404, "NOT_FOUND", "Notice not found")
    contracts_svc.get(db, actor, n.contract_id)
    if n.delivered_at:
        raise invalid_state("Delivery already recorded")
    n.delivered_at, n.delivery_evidence = _stamp(actor), evidence
    audit(db, actor, "notice.delivered", entity_type="contract", entity_id=n.contract_id, contract_id=n.contract_id,
          after={"notice_number": n.notice_number}, reason=evidence)
    return n


def request_arrangement(db: Session, actor: Actor, contract_id: uuid.UUID, until: date, terms_text: str) -> ApprovalRequest:
    c = contracts_svc.get(db, actor, contract_id)
    if c.status not in ACTIVE_LIKE:
        raise invalid_state("Arrangements apply to active contracts")
    if until <= actor.business_date:
        raise ApiError(422, "VALIDATION_ERROR", "Arrangement end date must be in the future")
    req = approvals.create(db, actor, "PAYMENT_ARRANGEMENT", "contract", c.id,
                           f"Payment arrangement hold on {c.contract_number} until {until}", terms_text,
                           payload={"until": until.isoformat()})
    db.add(PaymentArrangement(contract_id=c.id, until_date=until, terms_text=terms_text, approval_request_id=req.id,
                              requested_by=actor.user_id))
    return req


def _exec_arrangement(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    c = db.execute(select(PawnContract).where(PawnContract.id == req.entity_id).with_for_update()).scalar_one()
    arr = db.execute(select(PaymentArrangement).where(PaymentArrangement.approval_request_id == req.id)).scalar_one()
    arr.status = "ACTIVE"
    c.arrangement_until = arr.until_date
    return {"arrangement_until": arr.until_date.isoformat()}


def _reject_arrangement(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    arr = db.execute(select(PaymentArrangement).where(PaymentArrangement.approval_request_id == req.id)).scalar_one_or_none()
    if arr:
        arr.status = "REJECTED"
    return {}


# ------------------------------------------------------------------------------------------------ forfeiture eligibility


def forfeiture_eligibility(db: Session, c: PawnContract, today: date, policy: dict | None) -> dict:
    """FR-MAT-008 / BR-FOR-001/002. Returns {"eligible": bool, "checks": [...], "evidence": {...}}."""
    checks = []
    if policy is None:
        return {"eligible": False, "checks": [{"rule_id": "FR-CFG-011", "ok": False,
                                               "message": "Forfeiture policy not configured and approved — forfeiture disabled"}],
                "evidence": {}}
    ge = c.grace_end_date
    overdue = (today - ge).days if ge else 0
    need = int(policy["days_after_grace"])
    checks.append({"rule_id": "BR-OVD-001", "ok": bool(ge) and today > ge, "message": f"Past grace end ({ge})"})
    checks.append({"rule_id": "BR-FOR-001", "ok": overdue >= need,
                   "message": f"{overdue} day(s) after grace end; policy requires {need}"})
    term_start = ledger.current_terms(db, c).accrual_start_date
    notices = [n for n in db.execute(select(CustomerNotice).where(CustomerNotice.contract_id == c.id)).scalars()
               if n.issued_at.date() >= term_start]   # notices issued under the current term only
    wait = int(policy["waiting_period_days"])
    for nt in policy.get("required_notice_types", []):
        delivered = [n for n in notices if n.notice_type == nt and n.delivered_at is not None]
        ok = bool(delivered)
        checks.append({"rule_id": "BR-FOR-002", "ok": ok, "message": f"Notice {nt} issued and delivery recorded"})
        if ok:
            last = max(n.delivered_at for n in delivered).date()
            checks.append({"rule_id": "BR-FOR-001", "ok": (today - last).days >= wait,
                           "message": f"Waiting period of {wait} day(s) after {nt} notice delivered on {last}"})
    excl = int(policy.get("recent_payment_exclusion_days", 0))
    if excl:
        recent = db.execute(select(Payment.business_date).where(Payment.contract_id == c.id, Payment.status == "POSTED",
                                                                Payment.business_date > today - timedelta(days=excl))).first()
        checks.append({"rule_id": "FR-MAT-008", "ok": recent is None, "message": f"No payment in the last {excl} day(s)"})
    held = c.arrangement_until is not None and c.arrangement_until >= today
    checks.append({"rule_id": "FR-MAT-009", "ok": not held, "message": "No active payment arrangement"})
    return {"eligible": all(ch["ok"] for ch in checks), "checks": checks,
            "evidence": {"grace_end": ge.isoformat() if ge else None, "days_after_grace": overdue,
                         "notices": [{"type": n.notice_type, "number": n.notice_number, "issued_at": n.issued_at.isoformat(),
                                      "delivered_at": n.delivered_at.isoformat() if n.delivered_at else None,
                                      "method": n.delivery_method} for n in notices],
                         "contacts": db.execute(select(func.count()).where(ContactLog.contract_id == c.id)).scalar()}}


# ------------------------------------------------------------------------------------------------ daily evaluation


def reminder_text(c: PawnContract, cust, branch, days: int) -> tuple[str, str]:
    """Short bilingual reminder (subject, body) in the customer's preferred language."""
    shop = (branch.name_km if cust.preferred_language == "km" and branch.name_km else branch.name_en)
    phone = f" ({branch.phone})" if branch.phone else ""
    when = c.maturity_date.isoformat()
    if cust.preferred_language == "km":
        lead = "ថ្ងៃនេះ" if days == 0 else f"ក្នុងរយៈពេល {days} ថ្ងៃ ({when})"
        return (f"កិច្ចសន្យាបញ្ចាំ {c.contract_number} ដល់កាលកំណត់",
                f"{shop}៖ កិច្ចសន្យាបញ្ចាំ {c.contract_number} របស់អ្នកដល់កាលកំណត់{lead}។ សូមមកហាង{phone} ដើម្បីលោះ ឬបន្តកិច្ចសន្យា។")
    lead = "today" if days == 0 else f"in {days} day(s), on {when}"
    return (f"Pawn contract {c.contract_number} matures {lead}",
            f"{shop}: your pawn contract {c.contract_number} matures {lead}. Please visit the shop{phone} to redeem or renew.")


def customer_reminders(db: Session, branch_id: uuid.UUID, business_date: date, contracts, policy: dict) -> tuple[int, int]:
    """FR-MAT-003: reminders before and at maturity on contacts with consent; a staff call task otherwise (AC1).
    Idempotent per contract, maturity date, reminder day and channel."""
    from app.models.auth import Branch
    from app.models.customers import Customer
    from app.services import messaging
    branch = db.get(Branch, branch_id)
    queued = tasks = 0
    for c in contracts:
        if c.status != "ACTIVE":
            continue
        days = (c.maturity_date - business_date).days
        if not (days in policy["days_before"] or (policy["at_maturity"] and days == 0)):
            continue
        cust = db.get(Customer, c.customer_id)
        subject, body = reminder_text(c, cust, branch, days)
        sent = False
        for ch in policy["channels"]:
            if not messaging.enabled(ch):
                continue
            contact = messaging.customer_contact(db, cust.id, ch)
            if contact is None:
                continue
            m = messaging.queue(db, channel=ch, purpose="MATURITY_REMINDER", recipient=contact.value, subject=subject,
                                body=body, language=cust.preferred_language, branch_id=branch_id, customer_id=cust.id,
                                contract_id=c.id, dedupe_key=f"remind:{c.id}:{c.maturity_date}:{days}:{ch}")
            queued += m is not None
            sent = True
        if not sent:
            tasks += notifications.notify_permission(
                db, branch_id, "collections.record", "CONTRACT_MATURITY",
                f"Call {cust.full_name_en}: {c.contract_number} matures {c.maturity_date}",
                "No SMS/email consent on file (or messaging is off) — contact the customer and log the call.",
                link=f"/contracts/{c.id}", dedupe_key=f"remindtask:{c.id}:{c.maturity_date}:{days}") > 0
    return queued, tasks


def daily_evaluation(db: Session, actor: Actor, branch_id: uuid.UUID, business_date: date, triggered_by: str) -> dict:
    """FR-MAT-002: derived conditions evaluated per business date; idempotent (NFR-REL-004). Never forfeits (BR-FOR-001)."""
    existing = db.execute(select(DailyEvaluation).where(DailyEvaluation.branch_id == branch_id,
                                                        DailyEvaluation.business_date == business_date)).scalar_one_or_none()
    if existing and triggered_by == "SCHEDULE":
        return {"status": "already_evaluated", "counts": existing.counts}
    contracts = db.execute(select(PawnContract).where(PawnContract.branch_id == branch_id,
                                                      PawnContract.status.in_(ACTIVE_LIKE))).scalars().all()
    counts = {"CURRENT": 0, "MATURED": 0, "IN_GRACE": 0, "OVERDUE": 0, "maturing_soon": 0, "forfeiture_eligible": 0}
    alert_days = int(settings_svc.get(db, "maturity.staff_alert_days", 7))
    policy = settings_svc.get(db, "forfeiture.policy")
    maturing, overdue_new, eligible = [], [], []
    for c in contracts:
        cond = E.condition(business_date, c.maturity_date, c.grace_end_date)
        counts[cond] += 1
        if 0 <= (c.maturity_date - business_date).days <= alert_days:
            counts["maturing_soon"] += 1
            maturing.append(c)
        if cond == "OVERDUE" and (business_date - c.grace_end_date).days == 1:
            overdue_new.append(c)
        if cond == "OVERDUE" and c.status == "ACTIVE" and forfeiture_eligibility(db, c, business_date, policy)["eligible"]:
            counts["forfeiture_eligible"] += 1
            eligible.append(c)
    if maturing:
        notifications.notify_permission(db, branch_id, "collections.record", "CONTRACT_MATURITY",
                                        f"{len(maturing)} contract(s) mature within {alert_days} days",
                                        ", ".join(x.contract_number for x in maturing[:20]), link="/collections/maturing",
                                        dedupe_key=f"maturing:{business_date}")
    reminders = settings_svc.get(db, "notify.customer_reminders")
    if reminders:
        counts["reminders_queued"], counts["reminder_tasks"] = customer_reminders(db, branch_id, business_date, contracts, reminders)
    if overdue_new:
        notifications.notify_permission(db, branch_id, "collections.record", "OVERDUE_CONTRACT",
                                        f"{len(overdue_new)} contract(s) became overdue",
                                        ", ".join(x.contract_number for x in overdue_new[:20]), link="/collections/overdue",
                                        severity="WARNING", dedupe_key=f"overdue:{business_date}")
    if eligible:
        notifications.notify_permission(db, branch_id, "forfeiture.request", "FORFEITURE_REVIEW",
                                        f"{len(eligible)} contract(s) eligible for forfeiture review",
                                        "Review evidence before opening a review. Forfeiture is never automatic.",
                                        link="/forfeiture", dedupe_key=f"forfeit:{business_date}")
    integrity = integrity_check(db, branch_id)
    if integrity["differences"]:
        notifications.notify_permission(db, branch_id, "audit.view", "INTEGRITY_ALERT", "Ledger integrity differences detected",
                                        str(integrity["differences"][:5]), severity="CRITICAL",
                                        dedupe_key=f"integrity:{business_date}")
    if existing:
        existing.counts, existing.integrity, existing.triggered_by = counts, integrity, triggered_by
    else:
        db.add(DailyEvaluation(branch_id=branch_id, business_date=business_date, counts=counts, integrity=integrity,
                               triggered_by=triggered_by))
    audit(db, actor, "jobs.daily_evaluation", entity_type="branch", entity_id=branch_id, after={"date": business_date,
                                                                                               "counts": counts,
                                                                                               "integrity_ok": not integrity["differences"]},
          branch_id=branch_id)
    return {"status": "evaluated", "counts": counts, "integrity": integrity}


def recomputed_cache(db: Session, c: PawnContract) -> dict:
    """FR-PAY-012: the cached contract fields recomputed from posted records only (term versions, posted payments,
    renewals), independently of the services that maintain them."""
    from app.models.contracts import ContractRenewal, ContractTerms
    terms = db.get(ContractTerms, c.current_terms_id)
    versions = db.execute(select(ContractTerms).where(ContractTerms.contract_id == c.id, ContractTerms.version_no <= terms.version_no)
                          .order_by(ContractTerms.version_no.desc())).scalars().all()
    epoch = []                       # term versions since the last ORIGINAL or RENEWAL version (amendments continue it)
    for v in versions:
        epoch.append(v.id)
        if v.reason in ("ORIGINAL", "RENEWAL"):
            break
    posted = db.execute(select(Payment).where(Payment.contract_id == c.id, Payment.status == "POSTED",
                                              Payment.terms_id.in_(epoch)).order_by(Payment.received_at)).scalars().all()
    paid_to = [terms.accrual_start_date] + [p.interest_paid_to_after for p in posted
                                            if p.terms_id == terms.id and p.interest_paid_to_after]
    return {
        "interest_paid_to": max(paid_to),
        "overdue_charged_to": posted[-1].overdue_charged_to_after if posted else None,
        "maturity_date": terms.maturity_date,
        "grace_end_date": terms.grace_end_date,
        "renewal_count": db.execute(select(func.count()).select_from(ContractRenewal).where(
            ContractRenewal.contract_id == c.id, ContractRenewal.reversed_at.is_(None))).scalar(),
    }


INTEGRITY_CHUNK = 1000


def recomputed_cache_many(db: Session, contracts: list[PawnContract]) -> dict:
    """recomputed_cache() for many contracts with grouped queries; identical results."""
    from collections import defaultdict
    from app.models.contracts import ContractRenewal, ContractTerms
    ids = [c.id for c in contracts]
    versions = defaultdict(list)
    for v in db.execute(select(ContractTerms).where(ContractTerms.contract_id.in_(ids or [None]))
                        .order_by(ContractTerms.contract_id, ContractTerms.version_no.desc())).scalars():
        versions[v.contract_id].append(v)
    payments = defaultdict(list)
    for p in db.execute(select(Payment).where(Payment.contract_id.in_(ids or [None]), Payment.status == "POSTED")
                        .order_by(Payment.received_at)).scalars():
        payments[p.contract_id].append(p)
    renewals = dict(db.execute(select(ContractRenewal.contract_id, func.count()).where(
        ContractRenewal.contract_id.in_(ids or [None]), ContractRenewal.reversed_at.is_(None)).group_by(ContractRenewal.contract_id)).all())
    out = {}
    for c in contracts:
        terms = next(v for v in versions[c.id] if v.id == c.current_terms_id)
        epoch = []
        for v in versions[c.id]:
            if v.version_no > terms.version_no:
                continue
            epoch.append(v.id)
            if v.reason in ("ORIGINAL", "RENEWAL"):
                break
        posted = [p for p in payments[c.id] if p.terms_id in epoch]
        paid_to = [terms.accrual_start_date] + [p.interest_paid_to_after for p in posted
                                                if p.terms_id == terms.id and p.interest_paid_to_after]
        out[c.id] = {"interest_paid_to": max(paid_to),
                     "overdue_charged_to": posted[-1].overdue_charged_to_after if posted else None,
                     "maturity_date": terms.maturity_date, "grace_end_date": terms.grace_end_date,
                     "renewal_count": renewals.get(c.id, 0)}
    return out


def integrity_check(db: Session, branch_id: uuid.UUID) -> dict:
    """NFR-INT-004 / FR-PAY-012: allocations equal payments, no negative component balances, redeemed contracts settled,
    and every cached contract field equals its recomputation from the ledger and term history."""
    from app.models.contracts import PaymentAllocation
    diffs = []
    rows = db.execute(select(Payment.id, Payment.receipt_number, Payment.amount, func.coalesce(func.sum(PaymentAllocation.amount), 0))
                      .outerjoin(PaymentAllocation, (PaymentAllocation.payment_id == Payment.id) & (PaymentAllocation.status == "ACTIVE"))
                      .where(Payment.branch_id == branch_id, Payment.status == "POSTED")
                      .group_by(Payment.id, Payment.receipt_number, Payment.amount)).all()
    for pid, num, amount, alloc in rows:
        if alloc != amount:
            diffs.append({"type": "ALLOCATION_MISMATCH", "receipt": num, "amount": str(amount), "allocated": str(alloc)})
    checked = 0
    q = select(PawnContract).where(PawnContract.branch_id == branch_id,
                                   PawnContract.status.in_(("ACTIVE", "REDEMPTION_PAID", "REDEEMED", "FORFEITURE_REVIEW")))
    all_contracts = db.execute(q.order_by(PawnContract.id)).scalars().all()
    for i in range(0, len(all_contracts), INTEGRITY_CHUNK):            # grouped queries per chunk (NFR-PERF-006)
        chunk = all_contracts[i:i + INTEGRITY_CHUNK]
        states = ledger.states_many(db, chunk)
        caches = recomputed_cache_many(db, chunk)
        for c in chunk:
            st = states[c.id]
            for comp, v in (("PRINCIPAL", st.principal), ("INTEREST", st.interest_due), ("FEE", st.fees_due), ("OVERDUE", st.overdue_due)):
                if v < 0:
                    diffs.append({"type": "NEGATIVE_BALANCE", "contract": c.contract_number, "component": comp, "value": str(v)})
            if c.status == "REDEMPTION_PAID" and ledger.outstanding_total(st) != 0:
                diffs.append({"type": "REDEEMED_WITH_BALANCE", "contract": c.contract_number})
            checked += 1
            for field, expected in caches[c.id].items():
                cached = getattr(c, field)
                if cached != expected:
                    diffs.append({"type": "CACHE_MISMATCH", "contract": c.contract_number, "field": field,
                                  "cached": str(cached) if cached is not None else None,
                                  "recomputed": str(expected) if expected is not None else None})
    return {"checked_payments": len(rows), "checked_contracts": checked, "differences": diffs}


def eligible_contracts(db: Session, actor: Actor) -> list[dict]:
    policy = settings_svc.get(db, "forfeiture.policy")
    out = []
    for c in db.execute(overdue_query(actor, None, None)).scalars():
        e = forfeiture_eligibility(db, c, actor.business_date, policy)
        out.append({**contracts_svc.serialize(db, actor, c, with_quote=True), "eligibility": e})
    return out


approvals.register("PAYMENT_ARRANGEMENT", _exec_arrangement, _reject_arrangement, link=lambda r: f"/contracts/{r.entity_id}")
