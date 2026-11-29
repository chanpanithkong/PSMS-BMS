"""Notifications, document register, jobs (outbox), idempotency keys (SRS §8.13)."""
from sqlalchemy import Boolean, Index, PrimaryKeyConstraint, UniqueConstraint

from app.core.db import Base, CreatedMixin, IdMixin
from app.models.common import *  # noqa: F403


class Notification(IdMixin, CreatedMixin, Base):
    __tablename__ = "notifications"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    recipient_id: Mapped[uuid.UUID] = uuid_fk("users.id")
    type: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String(300))
    severity: Mapped[str] = mapped_column(String(10), default="INFO")   # INFO | WARNING | CRITICAL
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("recipient_id", "dedupe_key", name="uq_notification_dedupe"),
                      Index("ix_notifications_recipient", "recipient_id", "read_at"))


class DocumentRecord(IdMixin, Base):
    """Immutable register of generated official documents (FR-DOC-007)."""
    __tablename__ = "document_records"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    document_number: Mapped[str] = mapped_column(String(40), unique=True)
    doc_type: Mapped[str] = mapped_column(String(30))
    contract_id: Mapped[uuid.UUID | None] = uuid_fk("pawn_contracts.id", nullable=True, index=True)
    entity_type: Mapped[str | None] = mapped_column(String(30))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    template_id: Mapped[uuid.UUID | None] = uuid_fk("document_templates.id", nullable=True)
    template_version: Mapped[int | None] = mapped_column(Integer)
    language: Mapped[str] = mapped_column(String(2), default="en")
    file_id: Mapped[uuid.UUID] = uuid_fk("stored_files.id")
    sha256: Mapped[str] = mapped_column(String(64))
    data_snapshot: Mapped[dict] = mapped_column(JSONB)
    generated_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    is_reprint: Mapped[bool] = mapped_column(Boolean, default=False)
    original_id: Mapped[uuid.UUID | None] = uuid_fk("document_records.id", nullable=True)
    __table_args__ = (Index("ix_documents_entity", "entity_type", "entity_id"),)


class Job(IdMixin, CreatedMixin, Base):
    """Outbox / background jobs, claimed with FOR UPDATE SKIP LOCKED."""
    __tablename__ = "jobs"
    type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    dedupe_key: Mapped[str | None] = mapped_column(String(120), unique=True)
    status: Mapped[str] = mapped_column(String(12), default="PENDING")  # PENDING | RUNNING | DONE | FAILED
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (Index("ix_jobs_status_run", "status", "run_after"),)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    user_id: Mapped[uuid.UUID] = uuid_fk("users.id")
    key: Mapped[str] = mapped_column(String(80))
    endpoint: Mapped[str] = mapped_column(String(200))
    request_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="IN_PROGRESS")
    response_status: Mapped[int | None] = mapped_column(Integer)
    response_body: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (PrimaryKeyConstraint("user_id", "key"),)


class DailyEvaluation(IdMixin, CreatedMixin, Base):
    """Record of the daily maturity/overdue evaluation (FR-MAT-002, NFR-REL-004): one per branch and business date."""
    __tablename__ = "daily_evaluations"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    business_date: Mapped[date] = mapped_column(Date)
    counts: Mapped[dict] = mapped_column(JSONB)
    integrity: Mapped[dict | None] = mapped_column(JSONB)
    triggered_by: Mapped[str] = mapped_column(String(20))
    __table_args__ = (UniqueConstraint("branch_id", "business_date", name="uq_daily_evaluation"),)


class OutboundMessage(IdMixin, CreatedMixin, Base):
    """Outgoing email/SMS (FR-DOC-009, FR-MAT-003, FR-AUTH-004): queued in the transaction that causes it and sent by
    the worker, so a provider outage never blocks a posting. The row is the delivery log."""
    __tablename__ = "outbound_messages"
    __table_args__ = (UniqueConstraint("dedupe_key", name="uq_outbound_dedupe"),
                      Index("ix_outbound_customer_id", "customer_id"), Index("ix_outbound_contract_id", "contract_id"),
                      Index("ix_outbound_queue", "status", "run_after"))
    branch_id: Mapped[uuid.UUID | None] = uuid_fk("branches.id", nullable=True)
    channel: Mapped[str] = mapped_column(String(10))                 # EMAIL | SMS
    purpose: Mapped[str] = mapped_column(String(40))                 # PASSWORD_RESET | MATURITY_REMINDER | DOCUMENT
    recipient: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str | None] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(2), default="en")
    customer_id: Mapped[uuid.UUID | None] = uuid_fk("customers.id", nullable=True)
    user_id: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    contract_id: Mapped[uuid.UUID | None] = uuid_fk("pawn_contracts.id", nullable=True)
    document_id: Mapped[uuid.UUID | None] = uuid_fk("document_records.id", nullable=True)
    attachment_file_id: Mapped[uuid.UUID | None] = uuid_fk("stored_files.id", nullable=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="QUEUED")  # QUEUED | SENT | FAILED
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_error: Mapped[str | None] = mapped_column(Text)
    provider_reference: Mapped[str | None] = mapped_column(String(200))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    queued_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)


class PasswordResetToken(IdMixin, CreatedMixin, Base):
    """Self-service reset link (FR-AUTH-004): only a hash of the token is stored; single use, time-limited."""
    __tablename__ = "password_reset_tokens"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_reset_token_hash"),)
    user_id: Mapped[uuid.UUID] = uuid_fk("users.id", index=True)
    token_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_ip: Mapped[str | None] = mapped_column(String(64))

