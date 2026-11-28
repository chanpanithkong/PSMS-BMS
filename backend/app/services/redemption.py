"""Item release after redemption, exception release, release reversal (FR-RED-003…009, BR-REL-001…003, BR-AUT-003)."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError, invalid_state, not_found, rule
from app.core.numbering import next_number
from app.models.auth import ApprovalRequest
from app.models.contracts import ItemRelease, PawnContract, Payment
from app.models.items import ItemMovement, PawnItem
from app.services import approvals, contracts as contracts_svc, items as items_svc, jobs, ledger
from app.services import settings as settings_svc

REASON_CATEGORIES = ("COURT_ORDER", "SETTLEMENT_AGREEMENT", "WRITE_OFF", "LOST_TICKET", "OTHER")


def _approved_exception(db: Session, c: PawnContract) -> ApprovalRequest | None:
    used = select(ItemRelease.approval_request_id).where(ItemRelease.approval_request_id.is_not(None))
    return db.execute(select(ApprovalRequest).where(
        ApprovalRequest.entity_type == "contract", ApprovalRequest.entity_id == c.id,
        ApprovalRequest.request_type == "EXCEPTION_RELEASE", ApprovalRequest.status == "EXECUTED",
        ApprovalRequest.id.not_in(used)).order_by(ApprovalRequest.decided_at.desc())).scalars().first()


def readiness(db: Session, actor: Actor, c: PawnContract) -> dict:
    st = ledger.state(db, c) if c.current_terms_id else None
    outstanding = ledger.outstanding_total(st) if st else Decimal("0")
    exc = _approved_exception(db, c)
    blockers = []
    if c.status not in ("REDEMPTION_PAID",) and not (exc and c.status in ("ACTIVE", "FORFEITURE_REVIEW", "REDEMPTION_PAID")):
        blockers.append({"rule_id": "BR-REL-001", "message": f"Contract status is {c.status}; redemption payment not posted"})
    if outstanding != 0 and not exc:
        blockers.append({"rule_id": "BR-REL-001", "message": f"Items cannot be released while {outstanding} remains outstanding"})
    items = [(ci, it) for ci, it in contracts_svc.contract_items(db, c.id) if ci.active]
    for _, it in items:
        if items_svc.open_incident(db, it.id):
            blockers.append({"rule_id": "BR-ITM-006", "message": f"Item {it.item_number} has an open incident requiring manager review"})
        if it.status not in ("RELEASE_PENDING", "IN_CUSTODY"):
            blockers.append({"rule_id": "FR-ITM-010", "message": f"Item {it.item_number} is {it.status}"})
    cashier = None
    if c.redemption_payment_id:
        p = db.get(Payment, c.redemption_payment_id)
        cashier = p.recorded_by if p else None
    return {"outstanding": str(outstanding), "blockers": blockers, "exception_approved": bool(exc),
            "exception_request_id": str(exc.id) if exc else None, "redemption_cashier_id": str(cashier) if cashier else None,
            "sod_enforced": bool(settings_svc.get(db, "sod.cashier_cannot_release", True)),
            "representative_allowed": bool(settings_svc.get(db, "release.representative_allowed", False)),
            "items": [items_svc.serialize(db, actor, it) for _, it in items]}


def release(db: Session, actor: Actor, contract_id: uuid.UUID, data: dict) -> dict:
    c = contracts_svc.get(db, actor, contract_id, lock=True)
    items = [(ci, db.execute(select(PawnItem).where(PawnItem.id == it.id).with_for_update()).scalar_one())
             for ci, it in contracts_svc.contract_items(db, c.id) if ci.active]
    r = readiness(db, actor, c)
    if r["blockers"]:
        b = r["blockers"][0]
        raise rule(b["rule_id"], "; ".join(x["message"] for x in r["blockers"]), blockers=r["blockers"])
    exc = _approved_exception(db, c)
    # BR-REL-002: ticket presented (or approved lost-ticket procedure) and identity verified
    if data.get("lost_ticket"):
        needs = settings_svc.get(db, "release.lost_ticket_requires_approval")
        if (needs is None or needs) and not (exc and exc.payload.get("reason_category") == "LOST_TICKET"):
            raise rule("FR-RED-004", "Lost-ticket release requires an approved exception (reason LOST_TICKET)")
    else:
        presented = (data.get("ticket_number") or "").strip().upper()
        if not presented or presented.split("-R")[0] != (c.ticket_number or "").split("-R")[0]:
            raise rule("BR-REL-002", "The presented ticket number does not match this contract")
    v = data.get("verification") or {}
    if not v.get("identity_checked"):
        raise rule("BR-REL-002", "Identity of the recipient must be checked against the recorded ID")
    if data.get("is_representative"):
        if not settings_svc.get(db, "release.representative_allowed", False):
            raise rule("BR-REL-002", "Release to a representative is not permitted by policy")
        if not data.get("authorisation_file_id"):
            raise rule("BR-REL-002", "A recorded authorisation document is required for representatives")
    # BR-AUT-003: the cashier who posted the redemption payment must not release the items
    override = None
    if settings_svc.get(db, "sod.cashier_cannot_release", True) and r["redemption_cashier_id"] == str(actor.user_id):
        if settings_svc.get(db, "sod.single_employee_override_allowed", False) and data.get("sod_override_reason"):
            override = data["sod_override_reason"]
        else:
            raise ApiError(403, "PERMISSION_DENIED",
                           "The cashier who received the redemption payment cannot release the items (BR-AUT-003)",
                           rule_id="BR-AUT-003")
    rel = ItemRelease(contract_id=c.id, release_number=next_number(db, c.branch_id, "release", actor.business_date),
                      business_date=actor.business_date, released_by=actor.user_id,
                      recipient_name=data["recipient_name"], recipient_id_type=data["recipient_id_type"],
                      recipient_id_ref=data["recipient_id_ref"], is_representative=bool(data.get("is_representative")),
                      authorisation_file_id=data.get("authorisation_file_id"),
                      verification={**v, "ticket_presented": not data.get("lost_ticket"),
                                    "lost_ticket": bool(data.get("lost_ticket"))},
                      is_exception=exc is not None, approval_request_id=exc.id if exc else None, sod_override_reason=override,
                      condition_note=data.get("condition_note"), customer_acknowledged=bool(data.get("customer_acknowledged")))
    db.add(rel)
    db.flush()
    if exc and exc.payload.get("write_off"):
        st = ledger.state(db, c)
        for comp, amount in (("PRINCIPAL", st.principal), ("INTEREST", st.interest_due), ("FEE", st.fees_due),
                             ("OVERDUE", st.overdue_due)):
            if amount > 0:
                ledger.post_charge(db, c, c.current_terms_id, "WRITE_OFF", -amount, actor.business_date, "RELEASE", rel.id,
                                   actor.user_id, fee_code=comp, detail={"approval_request_id": str(exc.id)})
    for _, it in items:
        prev = it.status
        items_svc.transition(it, "RELEASED")
        items_svc.record_movement(db, actor, it, "RELEASE", None, f"Released to {rel.recipient_name} ({rel.release_number})",
                                  "release", rel.id, prev)
    c.status, c.closed_at = "REDEEMED", datetime.now(timezone.utc)
    c.row_version += 1
    jobs.enqueue(db, "documents.release", {"release_id": str(rel.id), "user_id": str(actor.user_id)}, f"docs:release:{rel.id}")
    audit(db, actor, "item.release", entity_type="contract", entity_id=c.id, contract_id=c.id,
          approval_request_id=exc.id if exc else None,
          after={"release_number": rel.release_number, "recipient": rel.recipient_name, "exception": rel.is_exception,
                 "items": [it.item_number for _, it in items], "sod_override": override})
    return {"release_id": str(rel.id), "release_number": rel.release_number, "contract_status": c.status,
            "items": [it.item_number for _, it in items], "is_exception": rel.is_exception}


def request_exception(db: Session, actor: Actor, contract_id: uuid.UUID, reason_category: str, incident_note: str,
                      write_off: bool) -> ApprovalRequest:
    c = contracts_svc.get(db, actor, contract_id)
    if c.status not in ("ACTIVE", "FORFEITURE_REVIEW", "REDEMPTION_PAID"):
        raise invalid_state(f"Exception release is not possible for a contract in status {c.status}")
    if reason_category not in REASON_CATEGORIES:
        raise ApiError(422, "VALIDATION_ERROR", f"Reason category must be one of {', '.join(REASON_CATEGORIES)}")
    st = ledger.state(db, c)
    return approvals.create(db, actor, "EXCEPTION_RELEASE", "contract", c.id,
                            f"Exception release of {c.contract_number} ({reason_category.replace('_', ' ').lower()})",
                            incident_note, amount=ledger.outstanding_total(st), currency=c.currency,
                            payload={"reason_category": reason_category, "write_off": write_off,
                                     "outstanding": str(ledger.outstanding_total(st)), "requires_owner": True,
                                     "requires_owner_rule": "BR-REL-003"})


def request_reversal(db: Session, actor: Actor, release_id: uuid.UUID, reason: str) -> ApprovalRequest:
    rel = db.get(ItemRelease, release_id)
    if rel is None:
        raise not_found("Release")
    c = contracts_svc.get(db, actor, rel.contract_id)
    if rel.reversed:
        raise invalid_state("Release already reversed")
    if rel.business_date != actor.business_date:
        raise ApiError(409, "INVALID_STATE", "Only same-day releases can be reversed (FR-RED-009)")
    return approvals.create(db, actor, "RELEASE_REVERSAL", "item_release", rel.id,
                            f"Reverse release {rel.release_number} of {c.contract_number}", reason,
                            exclude=[rel.released_by], payload={"contract_id": str(c.id)})


def _exec_exception(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    return {"approved": True}


def _exec_release_reversal(db: Session, actor: Actor, req: ApprovalRequest) -> dict:
    rel = db.execute(select(ItemRelease).where(ItemRelease.id == req.entity_id).with_for_update()).scalar_one()
    c = db.execute(select(PawnContract).where(PawnContract.id == rel.contract_id).with_for_update()).scalar_one()
    if rel.reversed or c.status != "REDEEMED":
        raise invalid_state("Release can no longer be reversed")
    rel.reversed, rel.reversed_at, rel.reversal_reason = True, datetime.now(timezone.utc), req.reason
    for ci, it in contracts_svc.contract_items(db, c.id):
        if ci.active and it.status == "RELEASED":
            last = db.execute(select(ItemMovement).where(ItemMovement.item_id == it.id, ItemMovement.movement_type == "RELEASE")
                              .order_by(ItemMovement.id.desc())).scalars().first()
            prev = items_svc.transition(it, "RELEASE_PENDING" if not rel.is_exception else "IN_CUSTODY", via_reversal=True)
            items_svc.record_movement(db, actor, it, "RELEASE_REVERSAL", last.from_location_id if last else None,
                                      f"Release {rel.release_number} reversed: {req.reason}", "release", rel.id, prev)
    c.status = "REDEMPTION_PAID" if not rel.is_exception else "ACTIVE"
    c.closed_at = None
    audit(db, actor, "item.release.reverse", entity_type="contract", entity_id=c.id, contract_id=c.id,
          approval_request_id=req.id, reason=req.reason)
    return {"contract_status": c.status}


approvals.register("EXCEPTION_RELEASE", _exec_exception, link=lambda r: f"/redemption/release?contract={r.entity_id}")
approvals.register("RELEASE_REVERSAL", _exec_release_reversal, link=lambda r: "/redemption/release")
