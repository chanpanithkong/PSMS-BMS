"""In-application notifications (FR-DOC-008). Email/SMS are optional and not implemented (FR-DOC-009 Could)."""
import uuid

from sqlalchemy import and_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.auth import Permission, Role, RolePermission, User, UserRole

TYPES = ("PENDING_APPROVAL", "APPROVAL_DECIDED", "CONTRACT_MATURITY", "OVERDUE_CONTRACT", "CASH_DISCREPANCY",
         "INVENTORY_INCIDENT", "MISSING_ITEM", "DAMAGED_ITEM", "FORFEITURE_REVIEW", "DISPOSAL_APPROVAL", "INTAKE_TASK",
         "RELEASE_TASK", "JOB_FAILED", "INTEGRITY_ALERT", "SYSTEM")


def users_with_permission(db: Session, branch_id: uuid.UUID, perm: str) -> list[uuid.UUID]:
    q = (select(User.id).join(UserRole, UserRole.user_id == User.id).join(Role, Role.id == UserRole.role_id)
         .join(RolePermission, RolePermission.role_id == Role.id).join(Permission, Permission.id == RolePermission.permission_id)
         .where(Permission.code == perm, User.status == "ACTIVE", Role.is_active.is_(True), User.branch_id == branch_id)
         .distinct())
    return list(db.execute(q).scalars())


def notify(db: Session, branch_id: uuid.UUID, recipients: list[uuid.UUID], type_: str, title: str, body: str = "",
           link: str | None = None, severity: str = "INFO", dedupe_key: str | None = None) -> int:
    from app.models.system import Notification
    n = 0
    for rid in dict.fromkeys(recipients):
        stmt = insert(Notification).values(id=uuid.uuid4(), branch_id=branch_id, recipient_id=rid, type=type_,
                                           title=title[:200], body=body, link=link, severity=severity,
                                           dedupe_key=dedupe_key)
        if dedupe_key:
            stmt = stmt.on_conflict_do_nothing(constraint="uq_notification_dedupe")
        res = db.execute(stmt.returning(Notification.id))
        n += 1 if res.first() is not None else 0
    return n


def notify_permission(db: Session, branch_id: uuid.UUID, perm: str, type_: str, title: str, body: str = "",
                      link: str | None = None, severity: str = "INFO", dedupe_key: str | None = None,
                      exclude: list[uuid.UUID] | None = None) -> int:
    ids = [u for u in users_with_permission(db, branch_id, perm) if u not in (exclude or [])]
    return notify(db, branch_id, ids, type_, title, body, link, severity, dedupe_key)
