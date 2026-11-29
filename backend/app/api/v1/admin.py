"""/users, /roles, /permissions, /approval-requests, /settings, /audit-logs, /notifications, /health."""
import csv
import io
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from app.api.v1.common import PageParams, Strict, paginate, row
from app.core.audit import audit
from app.core.context import Actor
from app.core.db import get_db
from app.core.deps import authenticated, public, require
from app.core.errors import ApiError, not_found
from app.core.permissions import APPROVAL_PERMISSION
from app.models.auth import ApprovalDecision, ApprovalRequest, AuditLog, AuthSession, Branch, Permission, Role, RolePermission, User, UserRole
from app.models.system import Notification
from app.services import approvals as approvals_svc
from app.services import auth as auth_svc
from app.services import settings as settings_svc

router = APIRouter()


# ------------------------------------------------------------------------------------------------ health


@router.get("/health/live", tags=["Health"], dependencies=[Depends(public)])
def live():
    return {"status": "ok"}


@router.get("/health/ready", tags=["Health"], dependencies=[Depends(public)])
def ready(db: Session = Depends(get_db, scope="function")):
    try:
        db.execute(text("SELECT 1"))
        version = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:
        raise ApiError(503, "INTERNAL_ERROR", "Database not ready")
    return {"status": "ready", "schema": version}


# ------------------------------------------------------------------------------------------------ users


class UserCreate(Strict):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=200)
    roles: list[str] = Field(min_length=1)
    temporary_password: str = Field(min_length=1, max_length=256)
    reason: str | None = Field(default=None, max_length=500)


class UserUpdate(Strict):
    display_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=200)
    roles: list[str] | None = None
    reason: str | None = Field(default=None, max_length=500)
    row_version: int | None = None


class StatusIn(Strict):
    status: str
    reason: str = Field(min_length=3, max_length=500)


class ResetIn(Strict):
    temporary_password: str = Field(min_length=1, max_length=256)
    reason: str = Field(min_length=3, max_length=500)


class ReasonIn(Strict):
    reason: str = Field(min_length=3, max_length=500)


def _user(db: Session, u: User) -> dict:
    now = datetime.now(timezone.utc)
    return row(u, ["id", "username", "display_name", "email", "status", "must_change_password", "last_login_at",
                   "created_at", "row_version", "branch_id"],
               roles=auth_svc.user_roles(db, u.id), locked=bool(u.locked_until and u.locked_until > now),
               mfa_enabled=u.mfa_secret_enc is not None,
               locked_until=u.locked_until)


@router.get("/users", tags=["Users"])
def list_users(q: str | None = None, status: str | None = None, role: str | None = None, params: PageParams = Depends(),
               actor: Actor = Depends(require("user.view")), db: Session = Depends(get_db, scope="function")):
    stmt = select(User).where(User.branch_id.in_(actor.branch_ids))
    if q:
        stmt = stmt.where(or_(User.username.ilike(f"%{q}%"), User.display_name.ilike(f"%{q}%")))
    if status:
        stmt = stmt.where(User.status == status)
    if role:
        stmt = stmt.where(User.id.in_(select(UserRole.user_id).join(Role).where(Role.code == role)))
    return paginate(db, stmt, params, lambda u: _user(db, u), {"username": User.username, "created_at": User.created_at},
                    User.username)


@router.post("/users", status_code=201, tags=["Users"])
def create_user(body: UserCreate, actor: Actor = Depends(require("user.manage")), db: Session = Depends(get_db, scope="function")):
    u = auth_svc.create_user(db, actor, body.username, body.display_name, body.email, body.roles,
                             body.temporary_password, body.reason)
    return _user(db, u)


@router.get("/users/{user_id}", tags=["Users"])
def get_user(user_id: uuid.UUID, actor: Actor = Depends(require("user.view")), db: Session = Depends(get_db, scope="function")):
    u = db.get(User, user_id)
    if u is None or u.branch_id not in actor.branch_ids:
        raise not_found("User")
    return _user(db, u)


@router.patch("/users/{user_id}", tags=["Users"])
def update_user(user_id: uuid.UUID, body: UserUpdate, actor: Actor = Depends(require("user.manage")),
                db: Session = Depends(get_db, scope="function")):
    u = auth_svc.update_user(db, actor, user_id, display_name=body.display_name, email=body.email, roles=body.roles,
                             reason=body.reason, row_version=body.row_version)
    return _user(db, u)


@router.post("/users/{user_id}/status", tags=["Users"])
def user_status(user_id: uuid.UUID, body: StatusIn, actor: Actor = Depends(require("user.manage")),
                db: Session = Depends(get_db, scope="function")):
    return _user(db, auth_svc.set_status(db, actor, user_id, body.status, body.reason))


@router.post("/users/{user_id}/unlock", tags=["Users"])
def unlock(user_id: uuid.UUID, body: ReasonIn, actor: Actor = Depends(require("user.manage")), db: Session = Depends(get_db, scope="function")):
    return _user(db, auth_svc.unlock(db, actor, user_id, body.reason))


@router.post("/users/{user_id}/reset-password", tags=["Users"])
def reset_password(user_id: uuid.UUID, body: ResetIn, actor: Actor = Depends(require("user.manage")),
                   db: Session = Depends(get_db, scope="function")):
    return _user(db, auth_svc.admin_reset_password(db, actor, user_id, body.temporary_password, body.reason))


# ------------------------------------------------------------------------------------------------ roles


class RoleCreate(Strict):
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z_]+$")
    name: str = Field(min_length=2, max_length=100)
    description: str | None = None
    copy_from: str | None = None
    reason: str = Field(min_length=3)


class Grant(Strict):
    code: str
    max_amount: str | None = None


class RolePermsIn(Strict):
    permissions: list[Grant]
    reason: str = Field(min_length=3)


@router.get("/roles", tags=["Roles"])
def list_roles(actor: Actor = Depends(require("user.view")), db: Session = Depends(get_db, scope="function")):
    roles = db.execute(select(Role).order_by(Role.is_system.desc(), Role.code)).scalars().all()
    grants = db.execute(select(RolePermission.role_id, Permission.code, RolePermission.max_amount)
                        .join(Permission, Permission.id == RolePermission.permission_id)).all()
    by_role: dict = {}
    for rid, code, band in grants:
        by_role.setdefault(rid, []).append({"code": code, "max_amount": str(band) if band is not None else None})
    counts = dict(db.execute(select(UserRole.role_id, func.count()).group_by(UserRole.role_id)).all())
    return [row(r, ["id", "code", "name", "description", "is_system", "is_active"],
                permissions=sorted(by_role.get(r.id, []), key=lambda g: g["code"]), user_count=counts.get(r.id, 0))
            for r in roles]


@router.post("/roles", status_code=201, tags=["Roles"])
def create_role(body: RoleCreate, actor: Actor = Depends(require("role.manage")), db: Session = Depends(get_db, scope="function")):
    r = auth_svc.create_role(db, actor, body.code, body.name, body.description, body.copy_from, body.reason)
    return row(r, ["id", "code", "name", "description", "is_system", "is_active"])


@router.put("/roles/{role_id}/permissions", tags=["Roles"])
def set_role_permissions(role_id: uuid.UUID, body: RolePermsIn, actor: Actor = Depends(require("role.manage")),
                         db: Session = Depends(get_db, scope="function")):
    r = auth_svc.set_role_permissions(db, actor, role_id, [g.model_dump() for g in body.permissions], body.reason)
    return {"id": str(r.id), "code": r.code}


@router.get("/permissions", tags=["Roles"])
def list_permissions(actor: Actor = Depends(require("user.view")), db: Session = Depends(get_db, scope="function")):
    return [row(p, ["id", "code", "module", "description", "is_sensitive"])
            for p in db.execute(select(Permission).order_by(Permission.module, Permission.code)).scalars()]


# ------------------------------------------------------------------------------------------------ approvals


def _approval(db: Session, r: ApprovalRequest, actor: Actor) -> dict:
    given = approvals_svc.approvals_of(db, r.id)
    names = dict(db.execute(select(User.id, User.display_name).where(
        User.id.in_([r.requested_by, r.decided_by] + [d.user_id for d in given]))).all())
    can = False
    if r.status == "PENDING" and not any(str(d.user_id) == str(actor.user_id) for d in given):
        try:
            approvals_svc.check_can_decide(actor, r)
            can = True
        except ApiError:
            can = False
    link = approvals_svc.LINKS.get(r.request_type)
    return row(r, ["id", "request_number", "request_type", "entity_type", "entity_id", "action", "amount", "currency",
                   "reason", "payload", "status", "requested_by", "requested_at", "decided_by", "decided_at",
                   "decision_note", "executed_at", "execution_result"],
               requested_by_name=names.get(r.requested_by), decided_by_name=names.get(r.decided_by),
               required_permission=APPROVAL_PERMISSION[r.request_type], can_decide=can,
               required_approvals=r.required_approvals or 1,
               approvals=[{"sequence": d.sequence, "user_id": str(d.user_id), "name": names.get(d.user_id),
                           "note": d.note, "decided_at": d.decided_at} for d in given],
               is_mine=str(r.requested_by) == str(actor.user_id))


@router.get("/approval-requests", tags=["Approvals"])
def list_approvals(status: str | None = None, request_type: str | None = None, mine: bool = False,
                   actionable: bool = False, entity_id: uuid.UUID | None = None, params: PageParams = Depends(),
                   actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    """Approvers see requests they may decide; every user sees their own requests (approval.view sees all)."""
    stmt = select(ApprovalRequest).where(ApprovalRequest.branch_id.in_(actor.branch_ids))
    decidable = [t for t, p in APPROVAL_PERMISSION.items() if actor.can(p)]
    if mine:
        stmt = stmt.where(ApprovalRequest.requested_by == actor.user_id)
    elif not actor.can("approval.view"):
        stmt = stmt.where(or_(ApprovalRequest.requested_by == actor.user_id, ApprovalRequest.request_type.in_(decidable)))
    if actionable:
        stmt = stmt.where(ApprovalRequest.status == "PENDING", ApprovalRequest.request_type.in_(decidable),
                          ApprovalRequest.requested_by != actor.user_id,
                          ~select(ApprovalDecision.id).where(ApprovalDecision.request_id == ApprovalRequest.id,
                                                             ApprovalDecision.user_id == actor.user_id).exists())
    if status:
        stmt = stmt.where(ApprovalRequest.status == status)
    if request_type:
        stmt = stmt.where(ApprovalRequest.request_type == request_type)
    if entity_id:
        stmt = stmt.where(ApprovalRequest.entity_id == entity_id)
    return paginate(db, stmt, params, lambda r: _approval(db, r, actor),
                    {"requested_at": ApprovalRequest.requested_at, "amount": ApprovalRequest.amount},
                    ApprovalRequest.requested_at.desc())


@router.get("/approval-requests/{request_id}", tags=["Approvals"])
def get_approval(request_id: uuid.UUID, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    r = db.get(ApprovalRequest, request_id)
    if r is None or r.branch_id not in actor.branch_ids:
        raise not_found("Approval request")
    if not (actor.can("approval.view") or str(r.requested_by) == str(actor.user_id)
            or actor.can(APPROVAL_PERMISSION[r.request_type])):
        raise not_found("Approval request")
    return _approval(db, r, actor)


class DecisionIn(Strict):
    decision: str = Field(pattern="^(APPROVE|REJECT)$")
    note: str | None = Field(default=None, max_length=1000)


@router.post("/approval-requests/{request_id}/decision", tags=["Approvals"])
def decide(request_id: uuid.UUID, body: DecisionIn, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    """Permission is checked per request type inside the service (FR-AUTH-012 AC1)."""
    r = approvals_svc.decide(db, actor, request_id, body.decision, body.note)
    return _approval(db, r, actor)


@router.post("/approval-requests/{request_id}/cancel", tags=["Approvals"])
def cancel(request_id: uuid.UUID, body: ReasonIn, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    return _approval(db, approvals_svc.cancel(db, actor, request_id, body.reason), actor)


# ------------------------------------------------------------------------------------------------ settings


class SettingIn(Strict):
    value: Any
    reason: str = Field(min_length=3, max_length=1000)
    legal_review_reference: str | None = Field(default=None, max_length=500)


@router.get("/settings", tags=["Settings"])
def list_settings(actor: Actor = Depends(require("settings.view")), db: Session = Depends(get_db, scope="function")):
    return settings_svc.describe(db)


@router.put("/settings/{key}", tags=["Settings"])
def put_setting(key: str, body: SettingIn, actor: Actor = Depends(require("settings.manage", "policy.manage", any_of=True)),
                db: Session = Depends(get_db, scope="function")):
    r = settings_svc.propose(db, actor, key, body.value, body.reason, body.legal_review_reference)
    return {"key": key, "version": r.version, "status": r.status,
            "approval_request_id": str(r.approval_request_id) if r.approval_request_id else None}


@router.get("/settings/public/runtime", tags=["Settings"])
def runtime_settings(actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    """Non-sensitive operational settings every signed-in user needs (payment methods, currencies, ID types)."""
    return {
        "payment_methods": settings_svc.get(db, "payment.methods") or ["CASH"],
        "currencies": settings_svc.get(db, "currency.enabled") or [],
        "id_types": settings_svc.get(db, "customer.accepted_id_types") or [],
        "required_customer_fields": settings_svc.get(db, "customer.required_fields") or [],
        "blind_count": bool(settings_svc.get(db, "cash.blind_count", False)),
        "representative_allowed": bool(settings_svc.get(db, "release.representative_allowed", False)),
        "max_items_per_contract": settings_svc.get(db, "contract.max_items", 1),
        "disposal_methods": settings_svc.get(db, "disposal.methods") or [],
        "forfeiture_enabled": settings_svc.get(db, "forfeiture.policy") is not None,
        "business_date": settings_svc.business_date(db).isoformat(),
        "timezone": settings_svc.get(db, "business.timezone"),
        "customer_photo_permitted": settings_svc.get(db, "customer.photo_permitted") is True,
    }


# ------------------------------------------------------------------------------------------------ sessions (FR-AUTH-007)


@router.get("/sessions", tags=["Users"])
def all_sessions(request: Request, actor: Actor = Depends(require("user.manage")), db: Session = Depends(get_db, scope="function")):
    """Every live session of users in the administrator's branches."""
    from app.api.v1.auth import session_row
    from app.services import auth as auth_svc
    users = {u.id: u for u in db.execute(select(User).where(User.branch_id.in_(actor.branch_ids))).scalars()}
    rows = db.execute(auth_svc.live_sessions_query(list(users)).order_by(AuthSession.last_seen_at.desc())).scalars()
    return [{**session_row(r, request.state.session_id), "user": {"id": str(r.user_id), "username": users[r.user_id].username,
                                                                   "name": users[r.user_id].display_name}} for r in rows]


class AdminRevokeIn(Strict):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/sessions/{session_id}/revoke", status_code=204, tags=["Users"])
def admin_revoke_session(session_id: uuid.UUID, body: AdminRevokeIn, request: Request,
                         actor: Actor = Depends(require("user.manage")), db: Session = Depends(get_db, scope="function")):
    from app.services import auth as auth_svc
    auth_svc.revoke_session(db, actor, session_id, body.reason, current_id=request.state.session_id, admin=True)
    return Response(status_code=204)


@router.post("/users/{user_id}/sessions/revoke", tags=["Users"])
def admin_revoke_user_sessions(user_id: uuid.UUID, body: AdminRevokeIn, request: Request,
                               actor: Actor = Depends(require("user.manage")), db: Session = Depends(get_db, scope="function")):
    """Sign a user out everywhere (lost device, suspected compromise)."""
    from app.services import auth as auth_svc
    u = db.get(User, user_id)
    if u is None or u.branch_id not in actor.branch_ids:
        raise not_found("User")
    n = auth_svc.revoke_all(db, u.id, "ADMIN_REVOKED", except_id=request.state.session_id)
    audit(db, actor, "auth.session_revoke_all", entity_type="user", entity_id=u.id, reason=body.reason, after={"sessions": n})
    return {"revoked": n}


@router.post("/users/{user_id}/mfa/reset", tags=["Users"])
def admin_reset_mfa(user_id: uuid.UUID, body: AdminRevokeIn, actor: Actor = Depends(require("user.manage")),
                    db: Session = Depends(get_db, scope="function")):
    """FR-AUTH-010: lost authenticator — clear two-step sign-in and sign the user out everywhere."""
    from app.services import mfa
    u = db.get(User, user_id)
    if u is None or u.branch_id not in actor.branch_ids:
        raise not_found("User")
    mfa.admin_reset(db, actor, u, body.reason)
    return {"mfa_enabled": False}


# ------------------------------------------------------------------------------------------------ branch profile


class BranchProfileIn(Strict):
    name_en: str = Field(min_length=2, max_length=200)
    name_km: str | None = Field(default=None, max_length=200)
    address: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=40, pattern=r"^[0-9+()\- ]*$")
    reason: str = Field(min_length=3, max_length=500)


BRANCH_FIELDS = ["id", "code", "name_en", "name_km", "address", "phone", "timezone", "default_currency", "is_active"]


@router.get("/branch-profile", tags=["Settings"])
def branch_profile(actor: Actor = Depends(require("settings.view")), db: Session = Depends(get_db, scope="function")):
    """FR-CFG-007: the shop/branch profile printed on contracts, tickets and receipts."""
    b = db.get(Branch, actor.branch_id)
    return row(b, BRANCH_FIELDS, can_edit=actor.can("settings.manage") or actor.can("policy.approve"))


@router.put("/branch-profile", tags=["Settings"])
def update_branch_profile(body: BranchProfileIn, actor: Actor = Depends(authenticated),
                          db: Session = Depends(get_db, scope="function")):
    if not (actor.can("settings.manage") or actor.can("policy.approve")):
        raise ApiError(403, "PERMISSION_DENIED", "Editing the branch profile requires settings.manage or policy.approve")
    b = db.execute(select(Branch).where(Branch.id == actor.branch_id).with_for_update()).scalar_one()
    fields = ("name_en", "name_km", "address", "phone")
    before = {k: getattr(b, k) for k in fields}
    after = {k: ((getattr(body, k) or "").strip() or None) for k in fields}
    if after == before:
        raise ApiError(422, "VALIDATION_ERROR", "No changes to save")
    for k, v in after.items():
        setattr(b, k, v)
    audit(db, actor, "branch.profile_update", entity_type="branch", entity_id=b.id, before=before, after=after,
          reason=body.reason)
    return row(b, BRANCH_FIELDS, can_edit=True)


# ------------------------------------------------------------------------------------------------ audit


def _audit_query(actor: Actor, date_from, date_to, user_id, action, entity_type, entity_id, contract_id, outcome):
    # FR-AUTH-011: own branches only; branch-less entries (anonymous sign-in attempts, system jobs) are security
    # records for the technical administrator and auditor.
    scope = AuditLog.branch_id.in_(actor.branch_ids)
    if "SYSADMIN" in actor.roles or "AUDITOR" in actor.roles:
        scope = or_(scope, AuditLog.branch_id.is_(None))
    stmt = select(AuditLog).where(scope)
    if "AUDITOR" not in actor.roles and "OWNER" not in actor.roles and "SYSADMIN" not in actor.roles:
        if "ACCOUNTANT" in actor.roles:   # ACCOUNTANT (finance) — limited view per Appendix A
            stmt = stmt.where(or_(AuditLog.action.like("payment.%"), AuditLog.action.like("cash.%"),
                                  AuditLog.action.like("refund.%"), AuditLog.action.like("contract.activate%"),
                                  AuditLog.action.like("disposal.%"), AuditLog.action.like("report.%")))
        else:                              # MANAGER (limited): no security/access events
            stmt = stmt.where(~AuditLog.action.like("auth.%"), ~AuditLog.action.like("access.%"))
    if date_from:
        stmt = stmt.where(AuditLog.occurred_at >= datetime.combine(date_from, datetime.min.time(), timezone.utc))
    if date_to:
        stmt = stmt.where(AuditLog.occurred_at < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), timezone.utc))
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if contract_id:
        stmt = stmt.where(or_(AuditLog.contract_id == contract_id, AuditLog.entity_id == str(contract_id)))
    if outcome:
        stmt = stmt.where(AuditLog.outcome == outcome)
    return stmt


AUDIT_FIELDS = ["id", "occurred_at", "business_date", "user_id", "username", "roles", "action", "entity_type",
                "entity_id", "contract_id", "before", "after", "reason", "approval_request_id", "request_id", "ip",
                "outcome", "amount"]


@router.get("/audit-logs", tags=["Audit"])
def audit_logs(date_from: date | None = None, date_to: date | None = None, user_id: uuid.UUID | None = None,
               action: str | None = None, entity_type: str | None = None, entity_id: str | None = None,
               contract_id: uuid.UUID | None = None, outcome: str | None = None, params: PageParams = Depends(),
               actor: Actor = Depends(require("audit.view")), db: Session = Depends(get_db, scope="function")):
    stmt = _audit_query(actor, date_from, date_to, user_id, action, entity_type, entity_id, contract_id, outcome)
    return paginate(db, stmt, params, lambda a: row(a, AUDIT_FIELDS), None, AuditLog.id.desc())


@router.get("/audit-logs/export", tags=["Audit"])
def audit_export(date_from: date | None = None, date_to: date | None = None, user_id: uuid.UUID | None = None,
                 action: str | None = None, entity_type: str | None = None, contract_id: uuid.UUID | None = None,
                 actor: Actor = Depends(require("audit.export")), db: Session = Depends(get_db, scope="function")):
    stmt = _audit_query(actor, date_from, date_to, user_id, action, entity_type, None, contract_id, None).order_by(AuditLog.id)
    rows = db.execute(stmt.limit(50000)).scalars().all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"PSMS audit export by {actor.username} at {datetime.now(timezone.utc).isoformat()} — confidential"])
    w.writerow(AUDIT_FIELDS)
    for a in rows:
        w.writerow([row(a, AUDIT_FIELDS)[f] for f in AUDIT_FIELDS])
    audit(db, actor, "audit.export", entity_type="audit_logs", after={"rows": len(rows), "filters": {
        "date_from": date_from, "date_to": date_to, "user_id": user_id, "action": action, "contract_id": contract_id}})
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=audit-export.csv"})


# ------------------------------------------------------------------------------------------------ notifications


@router.get("/notifications", tags=["Notifications"])
def notifications(status: str = Query("active", pattern="^(active|unread|archived|all)$"), params: PageParams = Depends(),
                  actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    stmt = select(Notification).where(Notification.recipient_id == actor.user_id)
    if status == "unread":
        stmt = stmt.where(Notification.read_at.is_(None), Notification.archived_at.is_(None))
    elif status == "active":
        stmt = stmt.where(Notification.archived_at.is_(None))
    elif status == "archived":
        stmt = stmt.where(Notification.archived_at.is_not(None))
    page = paginate(db, stmt, params, lambda n: row(n, ["id", "type", "title", "body", "link", "severity", "created_at",
                                                         "read_at", "archived_at"]), None, Notification.created_at.desc())
    page["unread"] = db.execute(select(func.count()).where(Notification.recipient_id == actor.user_id,
                                                           Notification.read_at.is_(None),
                                                           Notification.archived_at.is_(None))).scalar()
    return page


class NotifAction(Strict):
    ids: list[uuid.UUID] | None = None
    action: str = Field(pattern="^(read|unread|archive)$")
    all: bool = False


@router.post("/notifications/mark", tags=["Notifications"])
def mark(body: NotifAction, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    stmt = select(Notification).where(Notification.recipient_id == actor.user_id)
    if not body.all:
        stmt = stmt.where(Notification.id.in_(body.ids or []))
    now = datetime.now(timezone.utc)
    n = 0
    for notif in db.execute(stmt).scalars():
        if body.action == "read":
            notif.read_at = notif.read_at or now
        elif body.action == "unread":
            notif.read_at = None
        else:
            notif.archived_at, notif.read_at = now, notif.read_at or now
        n += 1
    return {"updated": n}


class RetentionRunIn(Strict):
    reason: str = Field(min_length=3, max_length=1000)


@router.get("/retention/preview", tags=["Administration"])
def retention_preview(actor: Actor = Depends(require("privacy.retention.request", "privacy.retention.approve", any_of=True)),
                      db: Session = Depends(get_db, scope="function")):
    """NFR-PRIV-004: what a retention run would anonymise today (nothing is changed)."""
    from app.services import retention
    return retention.preview(db, actor)


@router.post("/retention/runs", status_code=201, tags=["Administration"])
def retention_request(body: RetentionRunIn, actor: Actor = Depends(require("privacy.retention.request")),
                      db: Session = Depends(get_db, scope="function")):
    """Raise a DATA_RETENTION request; the run executes only when the business owner approves it."""
    from app.services import retention
    return retention.request_run(db, actor, body.reason)

