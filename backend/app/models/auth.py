"""Authentication, RBAC, branches and approvals (SRS §8.3–8.4)."""
from sqlalchemy import BigInteger, Boolean, Index, LargeBinary, PrimaryKeyConstraint, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import INET

from app.core.db import Base, CreatedMixin, IdMixin
from app.models.common import *  # noqa: F403

USER_STATUSES = ("ACTIVE", "INACTIVE", "LOCKED", "PENDING")
APPROVAL_TYPES = ("LOAN_LIMIT", "CONTRACT_AMENDMENT", "PAYMENT_REVERSAL", "REFUND", "FEE_WAIVER", "CASH_DIFFERENCE",
                  "CASH_TRANSFER", "EXCEPTION_RELEASE", "FORFEITURE", "DISPOSAL", "POLICY_CHANGE", "SESSION_REOPEN",
                  "RENEWAL_EXCEPTION", "CUSTOMER_OVERRIDE", "VALUATION_EXCEPTION", "RELEASE_REVERSAL",
                  "PAYMENT_ARRANGEMENT", "EXPENSE", "DATA_RETENTION")
APPROVAL_STATUSES = ("PENDING", "APPROVED", "REJECTED", "CANCELLED", "EXECUTED")


class Branch(IdMixin, CreatedMixin, Base):
    __tablename__ = "branches"
    code: Mapped[str] = mapped_column(String(10), unique=True)
    name_en: Mapped[str] = mapped_column(String(200))
    name_km: Mapped[str | None] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(40))
    timezone: Mapped[str] = mapped_column(String(64))
    default_currency: Mapped[str] = mapped_column(String(3))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class User(IdMixin, CreatedMixin, Base):
    __tablename__ = "users"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    username: Mapped[str] = mapped_column(String(80))
    display_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    preferred_language: Mapped[str] = mapped_column(String(2), default="en")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # FR-AUTH-010: TOTP secret (encrypted), enrolment in progress, last accepted step, hashed recovery codes
    mfa_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    mfa_pending_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    mfa_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mfa_last_step: Mapped[int | None] = mapped_column(BigInteger)
    mfa_recovery_hashes: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    created_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        enum_check("status", USER_STATUSES, "ck_users_status"),
        enum_check("preferred_language", ("en", "km"), "ck_users_language"),
        Index("uq_users_username_ci", text("lower(username)"), unique=True),
        Index("ix_users_branch_status", "branch_id", "status"),
    )


class Role(IdMixin, CreatedMixin, Base):
    __tablename__ = "roles"
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Permission(IdMixin, Base):
    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(String(80), unique=True)
    module: Mapped[str] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(Text)
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=False)


class UserRole(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[uuid.UUID] = uuid_fk("users.id")
    role_id: Mapped[uuid.UUID] = uuid_fk("roles.id")
    branch_id: Mapped[uuid.UUID | None] = uuid_fk("branches.id", nullable=True)
    assigned_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (PrimaryKeyConstraint("user_id", "role_id"),)


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[uuid.UUID] = uuid_fk("roles.id")
    permission_id: Mapped[uuid.UUID] = uuid_fk("permissions.id")
    max_amount: Mapped[Decimal | None] = mapped_column(MONEY)  # approval band; NULL = unlimited
    granted_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (PrimaryKeyConstraint("role_id", "permission_id"),)


class AuthSession(IdMixin, CreatedMixin, Base):
    __tablename__ = "auth_sessions"
    user_id: Mapped[uuid.UUID] = uuid_fk("users.id", index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))   # absolute lifetime
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoke_reason: Mapped[str | None] = mapped_column(String(100))
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)


class ApprovalRequest(IdMixin, Base):
    __tablename__ = "approval_requests"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    request_number: Mapped[str] = mapped_column(String(40), unique=True)
    request_type: Mapped[str] = mapped_column(String(30))
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal | None] = mapped_column(MONEY)
    currency: Mapped[str | None] = mapped_column(String(3))
    reason: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="PENDING")
    requested_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # users who must not approve (requester + creator of underlying transaction), BR-AUT-002
    excluded_approvers: Mapped[list] = mapped_column(JSONB, default=list)
    decided_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    execution_result: Mapped[dict | None] = mapped_column(JSONB)
    # distinct approvals needed, fixed when the request is raised (FR-CFG-005)
    required_approvals: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __table_args__ = (
        CheckConstraint("required_approvals BETWEEN 1 AND 5", name="ck_approval_required_count"),
        enum_check("request_type", APPROVAL_TYPES, "ck_approval_type"),
        enum_check("status", APPROVAL_STATUSES, "ck_approval_status"),
        CheckConstraint("decided_by IS NULL OR decided_by <> requested_by", name="ck_approval_not_self"),
        Index("ix_approval_branch_status_type", "branch_id", "status", "request_type"),
        Index("ix_approval_entity", "entity_type", "entity_id"),
    )


class ApprovalDecision(IdMixin, Base):
    """One approval of a request by one user; immutable (FR-CFG-005). Rejections end the request and are recorded on
    the request itself."""
    __tablename__ = "approval_decisions"
    request_id: Mapped[uuid.UUID] = uuid_fk("approval_requests.id", index=True)
    user_id: Mapped[uuid.UUID] = uuid_fk("users.id")
    sequence: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("request_id", "user_id", name="uq_approval_decision_user"),
                      UniqueConstraint("request_id", "sequence", name="uq_approval_decision_seq"))


class AuditLog(Base):
    """Append-only (BR-AUD-001). Application role receives INSERT/SELECT only (migration)."""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    business_date: Mapped[date | None] = mapped_column(Date)
    branch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    username: Mapped[str | None] = mapped_column(String(80))
    roles: Mapped[list | None] = mapped_column(JSONB)
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    contract_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict | None] = mapped_column(JSONB)
    reason: Mapped[str | None] = mapped_column(Text)
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    request_id: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(String(20), default="SUCCESS")
    amount: Mapped[Decimal | None] = mapped_column(MONEY)
    __table_args__ = (Index("ix_audit_entity", "entity_type", "entity_id"),)
