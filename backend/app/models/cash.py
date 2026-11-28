"""Cash management (SRS §8.12)."""
from sqlalchemy import BigInteger, Boolean, Computed, Index, text

from app.core.db import Base, CreatedMixin, IdMixin
from app.models.common import *  # noqa: F403

SESSION_STATUSES = ("OPEN", "PENDING_APPROVAL", "CLOSED", "REOPENED", "PENDING_OPENING", "CANCELLED")
MOVEMENT_PURPOSES = ("OPENING_FLOAT", "LOAN_DISBURSEMENT", "REPAYMENT_PRINCIPAL", "REPAYMENT_INTEREST", "REPAYMENT_FEE",
                     "REPAYMENT_OVERDUE", "CASH_ROUNDING", "CUSTOMER_CREDIT", "REFUND", "REVERSAL", "DISPOSAL_PROCEEDS",
                     "TRANSFER_IN", "TRANSFER_OUT", "EXPENSE", "OVER_SHORT")


class CashierSession(IdMixin, CreatedMixin, Base):
    __tablename__ = "cashier_sessions"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    session_number: Mapped[str] = mapped_column(String(40), unique=True)
    drawer_id: Mapped[uuid.UUID] = uuid_fk("cash_drawers.id")
    cashier_id: Mapped[uuid.UUID] = uuid_fk("users.id")
    currency: Mapped[str] = mapped_column(String(3))
    business_date: Mapped[date] = mapped_column(Date)
    opening_amount: Mapped[Decimal] = mapped_column(MONEY)
    opening_source: Mapped[str] = mapped_column(String(20))   # VAULT_TRANSFER | PREVIOUS_CLOSING | OTHER
    opening_denominations: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="OPEN")
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reopen_count: Mapped[int] = mapped_column(Integer, default=0)
    # FR-CSH-001 AC2: the amount the float should equal (previous closing count, or the confirming user's count)
    opening_expected_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    opening_reference_session_id: Mapped[uuid.UUID | None] = uuid_fk("cashier_sessions.id", nullable=True)
    opening_confirmed_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    opening_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opening_confirmed_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    opening_approval_request_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    opening_note: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        enum_check("status", SESSION_STATUSES, "ck_session_status"),
        CheckConstraint("opening_confirmed_by IS NULL OR opening_confirmed_by <> cashier_id", name="ck_session_opening_dual"),
        CheckConstraint("opening_amount >= 0", name="ck_session_opening"),
        Index("uq_session_open_cashier", "cashier_id", unique=True, postgresql_where=text("status IN ('OPEN','REOPENED')")),
        Index("uq_session_open_drawer", "drawer_id", unique=True, postgresql_where=text("status IN ('OPEN','REOPENED')")),
    )


class CashMovement(Base):
    """Append-only (BR-CSH-002)."""
    __tablename__ = "cash_movements"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[uuid.UUID] = uuid_fk("cashier_sessions.id", index=True)
    direction: Mapped[str] = mapped_column(String(3))
    purpose: Mapped[str] = mapped_column(String(24))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    source_type: Mapped[str] = mapped_column(String(24))
    source_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    contract_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    reference: Mapped[str | None] = mapped_column(String(100))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    business_date: Mapped[date] = mapped_column(Date)
    user_id: Mapped[uuid.UUID] = uuid_fk("users.id")
    __table_args__ = (enum_check("direction", ("IN", "OUT"), "ck_cash_direction"),
                      enum_check("purpose", MOVEMENT_PURPOSES, "ck_cash_purpose"),
                      CheckConstraint("amount > 0", name="ck_cash_amount"))


class CashTransfer(IdMixin, CreatedMixin, Base):
    __tablename__ = "cash_transfers"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    transfer_number: Mapped[str] = mapped_column(String(40), unique=True)
    from_type: Mapped[str] = mapped_column(String(8))
    from_session_id: Mapped[uuid.UUID | None] = uuid_fk("cashier_sessions.id", nullable=True)
    to_type: Mapped[str] = mapped_column(String(8))
    to_session_id: Mapped[uuid.UUID | None] = uuid_fk("cashier_sessions.id", nullable=True)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    sent_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    received_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approval_request_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    __table_args__ = (enum_check("from_type", ("SESSION", "VAULT", "BANK"), "ck_transfer_from"),
                      enum_check("to_type", ("SESSION", "VAULT", "BANK"), "ck_transfer_to"),
                      enum_check("status", ("PENDING_APPROVAL", "PENDING", "CONFIRMED", "CANCELLED", "REJECTED"), "ck_transfer_status"),
                      CheckConstraint("amount > 0", name="ck_transfer_amount"),
                      CheckConstraint("received_by IS NULL OR received_by <> sent_by", name="ck_transfer_dual"))


class CashReconciliation(IdMixin, CreatedMixin, Base):
    __tablename__ = "cash_reconciliations"
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("cashier_sessions.id", ondelete="RESTRICT"), index=True)
    sequence: Mapped[int] = mapped_column(Integer, default=1)    # >1 after reopening
    expected_amount: Mapped[Decimal] = mapped_column(MONEY)
    counted_amount: Mapped[Decimal] = mapped_column(MONEY)
    difference: Mapped[Decimal] = mapped_column(MONEY, Computed("counted_amount - expected_amount", persisted=True))
    denominations: Mapped[dict | None] = mapped_column(JSONB)
    explanation: Mapped[str | None] = mapped_column(Text)
    tolerance: Mapped[Decimal | None] = mapped_column(MONEY)
    status: Mapped[str] = mapped_column(String(20))   # WITHIN_TOLERANCE | PENDING_APPROVAL | APPROVED | REJECTED
    approval_request_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    reconciled_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    reconciled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OperatingExpense(IdMixin, Base):
    """Petty-cash operating expense paid from a cashier session (FR-CSH-006). Never edited once posted."""
    __tablename__ = "operating_expenses"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    expense_number: Mapped[str] = mapped_column(String(30), unique=True)
    session_id: Mapped[uuid.UUID] = uuid_fk("cashier_sessions.id")
    category_code: Mapped[str] = mapped_column(String(30))
    description: Mapped[str] = mapped_column(Text)
    payee: Mapped[str | None] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    receipt_reference: Mapped[str] = mapped_column(String(100))
    business_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="PENDING_APPROVAL")
    approval_request_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    cash_movement_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("cash_movements.id", ondelete="RESTRICT"))
    recorded_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("amount > 0", name="ck_expense_amount"),
                      enum_check("status", ("PENDING_APPROVAL", "POSTED", "REJECTED", "CANCELLED"), "ck_expense_status"),
                      CheckConstraint("status <> 'POSTED' OR cash_movement_id IS NOT NULL", name="ck_expense_posted_has_movement"),
                      Index("ix_expense_branch_date", "branch_id", "business_date"))

