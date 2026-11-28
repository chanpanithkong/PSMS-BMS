"""Contracts, term versions, renewals, amendments, notices, ledger, payments, releases, forfeiture, disposal
(SRS §8.7–8.11)."""
from sqlalchemy import Boolean, Index, PrimaryKeyConstraint, UniqueConstraint, text

from app.core.db import Base, CreatedMixin, IdMixin
from app.models.common import *  # noqa: F403

CONTRACT_STATUSES = ("DRAFT", "PENDING_APPROVAL", "APPROVED", "ACTIVE", "REDEMPTION_PAID", "REDEEMED",
                     "FORFEITURE_REVIEW", "FORFEITED", "CANCELLED")
CHARGE_COMPONENTS = ("PRINCIPAL", "INTEREST", "FEE", "OVERDUE", "CASH_ROUNDING", "WRITE_OFF", "WAIVER")
ALLOC_COMPONENTS = ("FEE", "OVERDUE", "INTEREST", "PRINCIPAL", "CASH_ROUNDING", "CREDIT")
PAYMENT_TYPES = ("REPAYMENT", "RENEWAL", "REDEMPTION", "ORIGINATION_DEDUCTION")


class PawnContract(IdMixin, CreatedMixin, Base):
    __tablename__ = "pawn_contracts"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    draft_number: Mapped[str] = mapped_column(String(40), unique=True)
    contract_number: Mapped[str | None] = mapped_column(String(40), unique=True)
    ticket_number: Mapped[str | None] = mapped_column(String(44), unique=True)
    customer_id: Mapped[uuid.UUID] = uuid_fk("customers.id", index=True)
    loan_product_id: Mapped[uuid.UUID] = uuid_fk("loan_products.id")
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    currency: Mapped[str] = mapped_column(String(3))
    requested_principal: Mapped[Decimal] = mapped_column(MONEY)
    requested_start_date: Mapped[date] = mapped_column(Date)
    current_terms_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # FK added in migration (cycle)
    maturity_date: Mapped[date | None] = mapped_column(Date)          # cache of current terms (indexed lists)
    grace_end_date: Mapped[date | None] = mapped_column(Date)
    interest_paid_to: Mapped[date | None] = mapped_column(Date)       # updated only by posting services
    overdue_charged_to: Mapped[date | None] = mapped_column(Date)
    renewal_count: Mapped[int] = mapped_column(Integer, default=0)
    ltv: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    approval_request_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    approval_reasons: Mapped[list] = mapped_column(JSONB, default=list)
    created_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disbursement_method: Mapped[str | None] = mapped_column(String(20))
    disbursement_reference: Mapped[str | None] = mapped_column(String(100))
    net_disbursed: Mapped[Decimal | None] = mapped_column(MONEY)
    disbursement_session_id: Mapped[uuid.UUID | None] = uuid_fk("cashier_sessions.id", nullable=True)
    redemption_payment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    arrangement_until: Mapped[date | None] = mapped_column(Date)
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        enum_check("status", CONTRACT_STATUSES, "ck_contract_status"),
        CheckConstraint("requested_principal > 0", name="ck_contract_principal"),
        Index("ix_contracts_branch_status", "branch_id", "status"),
        Index("ix_contracts_status_maturity", "status", "maturity_date"),
    )


class ContractItem(Base):
    __tablename__ = "contract_items"
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id")
    item_id: Mapped[uuid.UUID] = uuid_fk("pawn_items.id")
    assessed_value_at_pledge: Mapped[Decimal] = mapped_column(MONEY)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (
        PrimaryKeyConstraint("contract_id", "item_id", name="pk_contract_items"),
        Index("uq_contract_item_active", "item_id", unique=True, postgresql_where=text("active")),  # BR-ITM-004
    )


class ContractTerms(IdMixin, CreatedMixin, Base):
    """Insert-only term versions (BR-CTR-003)."""
    __tablename__ = "contract_terms"
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id", index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(12))
    effective_from: Mapped[date] = mapped_column(Date)
    principal_at_start: Mapped[Decimal] = mapped_column(MONEY)
    start_date: Mapped[date] = mapped_column(Date)
    accrual_start_date: Mapped[date] = mapped_column(Date)
    maturity_date: Mapped[date] = mapped_column(Date)
    grace_end_date: Mapped[date] = mapped_column(Date)
    interest_method: Mapped[str] = mapped_column(String(2))
    rate: Mapped[Decimal] = mapped_column(RATE)
    rate_unit: Mapped[str] = mapped_column(String(12))
    params: Mapped[dict] = mapped_column(JSONB)          # full copy of product parameters incl. fees
    product_id: Mapped[uuid.UUID] = uuid_fk("loan_products.id")
    product_code: Mapped[str] = mapped_column(String(30))
    product_version: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    __table_args__ = (UniqueConstraint("contract_id", "version_no", name="uq_terms_version"),
                      enum_check("reason", ("ORIGINAL", "RENEWAL", "AMENDMENT"), "ck_terms_reason"),
                      CheckConstraint("maturity_date >= start_date AND grace_end_date >= maturity_date", name="ck_terms_dates"))


class ContractRenewal(IdMixin, CreatedMixin, Base):
    __tablename__ = "contract_renewals"
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id", index=True)
    renewal_no: Mapped[int] = mapped_column(Integer)
    renewal_date: Mapped[date] = mapped_column(Date)
    previous_terms_id: Mapped[uuid.UUID] = uuid_fk("contract_terms.id")
    new_terms_id: Mapped[uuid.UUID] = uuid_fk("contract_terms.id")
    payment_id: Mapped[uuid.UUID | None] = uuid_fk("payments.id", nullable=True)
    previous_maturity: Mapped[date] = mapped_column(Date)
    new_maturity: Mapped[date] = mapped_column(Date)
    amount_paid: Mapped[Decimal] = mapped_column(MONEY)
    principal_reduction: Mapped[Decimal] = mapped_column(MONEY, default=0)
    capitalised_interest: Mapped[Decimal] = mapped_column(MONEY, default=0)
    ticket_number: Mapped[str] = mapped_column(String(44))
    approval_request_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    performed_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("contract_id", "renewal_no", name="uq_renewal_no"),)


class ContractAmendment(IdMixin, CreatedMixin, Base):
    __tablename__ = "contract_amendments"
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id", index=True)
    amendment_type: Mapped[str] = mapped_column(String(30))
    before: Mapped[dict] = mapped_column(JSONB)
    after: Mapped[dict] = mapped_column(JSONB)
    effective_from: Mapped[date] = mapped_column(Date)
    new_terms_id: Mapped[uuid.UUID | None] = uuid_fk("contract_terms.id", nullable=True)
    approval_request_id: Mapped[uuid.UUID] = uuid_fk("approval_requests.id")
    status: Mapped[str] = mapped_column(String(12), default="PENDING")
    requested_by: Mapped[uuid.UUID] = uuid_fk("users.id")


class CustomerNotice(IdMixin, CreatedMixin, Base):
    __tablename__ = "customer_notices"
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id", index=True)
    notice_number: Mapped[str] = mapped_column(String(40), unique=True)
    notice_type: Mapped[str] = mapped_column(String(30))
    document_record_id: Mapped[uuid.UUID | None] = uuid_fk("document_records.id", nullable=True)
    delivery_method: Mapped[str] = mapped_column(String(20))
    recipient: Mapped[str | None] = mapped_column(String(200))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_evidence: Mapped[str | None] = mapped_column(Text)
    issued_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    __table_args__ = (enum_check("notice_type", ("MATURITY", "OVERDUE", "FINAL_PRE_FORFEITURE", "OTHER"), "ck_notice_type"),)


class PaymentArrangement(IdMixin, CreatedMixin, Base):
    __tablename__ = "payment_arrangements"
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id", index=True)
    until_date: Mapped[date] = mapped_column(Date)
    terms_text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="PENDING")  # PENDING | ACTIVE | REJECTED | ENDED
    approval_request_id: Mapped[uuid.UUID] = uuid_fk("approval_requests.id")
    requested_by: Mapped[uuid.UUID] = uuid_fk("users.id")


# ------------------------------------------------------------------------------------------- ledger


class LoanCharge(IdMixin, CreatedMixin, Base):
    """Authoritative debit ledger, insert-only (status may only change ACTIVE → REVERSED by reversal service)."""
    __tablename__ = "loan_charges"
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id")
    component: Mapped[str] = mapped_column(String(14))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    period_from: Mapped[date | None] = mapped_column(Date)
    period_to: Mapped[date | None] = mapped_column(Date)
    business_date: Mapped[date] = mapped_column(Date)
    fee_code: Mapped[str | None] = mapped_column(String(30))
    terms_id: Mapped[uuid.UUID] = uuid_fk("contract_terms.id")
    calc_detail: Mapped[dict | None] = mapped_column(JSONB)
    source_type: Mapped[str] = mapped_column(String(20))
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    reverses_charge_id: Mapped[uuid.UUID | None] = uuid_fk("loan_charges.id", nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")
    created_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    __table_args__ = (
        enum_check("component", CHARGE_COMPONENTS, "ck_charge_component"),
        enum_check("status", ("ACTIVE", "REVERSED"), "ck_charge_status"),
        enum_check("source_type", ("ACTIVATION", "PAYMENT", "RENEWAL", "REDEMPTION", "ADJUSTMENT", "WAIVER", "RELEASE",
                                   "FORFEITURE"), "ck_charge_source"),
        CheckConstraint("amount > 0 OR component IN ('CASH_ROUNDING','WAIVER','WRITE_OFF','INTEREST')", name="ck_charge_sign"),
        Index("ix_charges_contract_component", "contract_id", "component", "status"),
        Index("ix_charges_source", "source_type", "source_id"),
    )


class Payment(IdMixin, CreatedMixin, Base):
    __tablename__ = "payments"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    receipt_number: Mapped[str] = mapped_column(String(40), unique=True)
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id", index=True)
    payment_type: Mapped[str] = mapped_column(String(24))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    cash_rounding: Mapped[Decimal] = mapped_column(MONEY, default=0)
    currency: Mapped[str] = mapped_column(String(3))
    method: Mapped[str] = mapped_column(String(20))
    external_reference: Mapped[str | None] = mapped_column(String(100))
    business_date: Mapped[date] = mapped_column(Date, index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    cashier_session_id: Mapped[uuid.UUID | None] = uuid_fk("cashier_sessions.id", nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True)
    terms_id: Mapped[uuid.UUID] = uuid_fk("contract_terms.id")
    interest_paid_to_before: Mapped[date | None] = mapped_column(Date)
    interest_paid_to_after: Mapped[date | None] = mapped_column(Date)
    overdue_charged_to_before: Mapped[date | None] = mapped_column(Date)
    overdue_charged_to_after: Mapped[date | None] = mapped_column(Date)
    status_before: Mapped[str | None] = mapped_column(String(20))
    balances_after: Mapped[dict | None] = mapped_column(JSONB)
    duplicate_confirmation_reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="POSTED")
    recorded_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    notes: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        enum_check("payment_type", PAYMENT_TYPES, "ck_payment_type"),
        enum_check("status", ("POSTED", "REVERSED"), "ck_payment_status"),
        CheckConstraint("amount > 0", name="ck_payment_amount"),
        Index("ix_payments_method_ref", "method", "external_reference"),
    )


class PaymentAllocation(IdMixin, Base):
    __tablename__ = "payment_allocations"
    payment_id: Mapped[uuid.UUID] = uuid_fk("payments.id", index=True)
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id")
    component: Mapped[str] = mapped_column(String(14))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    period_from: Mapped[date | None] = mapped_column(Date)
    period_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")
    cancelled_by_reversal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    __table_args__ = (
        enum_check("component", ALLOC_COMPONENTS, "ck_alloc_component"),
        enum_check("status", ("ACTIVE", "CANCELLED"), "ck_alloc_status"),
        CheckConstraint("amount > 0 OR component = 'CASH_ROUNDING'", name="ck_alloc_amount"),
        Index("ix_alloc_contract_component", "contract_id", "component", "status"),
    )


class PaymentReversal(IdMixin, CreatedMixin, Base):
    __tablename__ = "payment_reversals"
    payment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("payments.id", ondelete="RESTRICT"), unique=True)
    reason: Mapped[str] = mapped_column(Text)
    approval_request_id: Mapped[uuid.UUID] = uuid_fk("approval_requests.id")
    reversed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    business_date: Mapped[date] = mapped_column(Date)
    cash_movement_id: Mapped[int | None] = mapped_column(Integer)
    refund_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reversed_by: Mapped[uuid.UUID] = uuid_fk("users.id")


class Refund(IdMixin, CreatedMixin, Base):
    __tablename__ = "refunds"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    refund_number: Mapped[str] = mapped_column(String(40), unique=True)
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id", index=True)
    customer_id: Mapped[uuid.UUID] = uuid_fk("customers.id")
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    source: Mapped[str] = mapped_column(String(20))        # REVERSAL | CREDIT
    source_payment_id: Mapped[uuid.UUID | None] = uuid_fk("payments.id", nullable=True)
    method: Mapped[str | None] = mapped_column(String(20))
    reference: Mapped[str | None] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="REQUESTED")
    approval_request_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    cash_movement_id: Mapped[int | None] = mapped_column(Integer)
    completed_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    __table_args__ = (CheckConstraint("amount > 0", name="ck_refund_amount"),
                      enum_check("status", ("LIABILITY", "REQUESTED", "APPROVED", "REJECTED", "COMPLETED"), "ck_refund_status"))


# ------------------------------------------------------------------------------------------- release / forfeiture / disposal


class ItemRelease(IdMixin, CreatedMixin, Base):
    __tablename__ = "item_releases"
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id", index=True)
    release_number: Mapped[str] = mapped_column(String(40), unique=True)
    released_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    business_date: Mapped[date] = mapped_column(Date)
    released_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    recipient_name: Mapped[str] = mapped_column(String(200))
    recipient_id_type: Mapped[str] = mapped_column(String(40))
    recipient_id_ref: Mapped[str] = mapped_column(String(60))
    is_representative: Mapped[bool] = mapped_column(Boolean, default=False)
    authorisation_file_id: Mapped[uuid.UUID | None] = uuid_fk("stored_files.id", nullable=True)
    verification: Mapped[dict] = mapped_column(JSONB)
    is_exception: Mapped[bool] = mapped_column(Boolean, default=False)
    approval_request_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    sod_override_reason: Mapped[str | None] = mapped_column(Text)
    condition_note: Mapped[str | None] = mapped_column(Text)
    customer_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    reversed: Mapped[bool] = mapped_column(Boolean, default=False)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reversal_reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (Index("uq_release_contract_active", "contract_id", unique=True, postgresql_where=text("NOT reversed")),)


class ForfeitureReview(IdMixin, CreatedMixin, Base):
    __tablename__ = "forfeiture_reviews"
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id", index=True)
    eligibility_snapshot: Mapped[dict] = mapped_column(JSONB)
    legal_check_confirmed_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    legal_check_reference: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    outstanding_at_forfeiture: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(24), default="OPEN")
    approval_request_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    requested_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (enum_check("status", ("OPEN", "APPROVED", "REJECTED", "CANCELLED_BY_PAYMENT"), "ck_forfeiture_status"),
                      Index("uq_forfeiture_open", "contract_id", unique=True, postgresql_where=text("status = 'OPEN'")))


class DisposalApproval(IdMixin, CreatedMixin, Base):
    __tablename__ = "disposal_approvals"
    item_id: Mapped[uuid.UUID] = uuid_fk("pawn_items.id", index=True)
    contract_id: Mapped[uuid.UUID] = uuid_fk("pawn_contracts.id")
    method: Mapped[str] = mapped_column(String(12))
    minimum_price: Mapped[Decimal] = mapped_column(MONEY)
    valuation_basis: Mapped[str] = mapped_column(Text)
    approval_request_id: Mapped[uuid.UUID] = uuid_fk("approval_requests.id")
    status: Mapped[str] = mapped_column(String(12), default="PENDING")   # PENDING | APPROVED | REJECTED | USED
    requested_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    __table_args__ = (enum_check("method", ("RETAIL_SALE", "AUCTION", "SCRAP", "OTHER"), "ck_disposal_method"),
                      CheckConstraint("minimum_price >= 0", name="ck_disposal_min_price"))


class ItemDisposal(IdMixin, CreatedMixin, Base):
    __tablename__ = "item_disposals"
    item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("pawn_items.id", ondelete="RESTRICT"), unique=True)
    disposal_number: Mapped[str] = mapped_column(String(40), unique=True)
    disposal_approval_id: Mapped[uuid.UUID] = uuid_fk("disposal_approvals.id")
    disposed_at: Mapped[date] = mapped_column(Date)
    method: Mapped[str] = mapped_column(String(12))
    buyer_details: Mapped[dict | None] = mapped_column(JSONB)
    sale_price: Mapped[Decimal] = mapped_column(MONEY)
    costs: Mapped[Decimal] = mapped_column(MONEY, default=0)
    handover_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    recorded_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    __table_args__ = (CheckConstraint("sale_price >= 0 AND costs >= 0", name="ck_disposal_amounts"),)


class DisposalProceeds(IdMixin, CreatedMixin, Base):
    __tablename__ = "disposal_proceeds"
    item_disposal_id: Mapped[uuid.UUID] = uuid_fk("item_disposals.id", index=True)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    method: Mapped[str] = mapped_column(String(20))
    cashier_session_id: Mapped[uuid.UUID | None] = uuid_fk("cashier_sessions.id", nullable=True)
    reference: Mapped[str | None] = mapped_column(String(100))
    receipt_number: Mapped[str] = mapped_column(String(40), unique=True)
    outstanding_apportioned: Mapped[Decimal] = mapped_column(MONEY)
    surplus_deficit: Mapped[Decimal] = mapped_column(MONEY)
    calculation_detail: Mapped[dict] = mapped_column(JSONB)
    surplus_handling: Mapped[str] = mapped_column(String(30))
    recorded_by: Mapped[uuid.UUID] = uuid_fk("users.id")
