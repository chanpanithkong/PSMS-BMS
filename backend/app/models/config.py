"""Configuration: settings, numbering, holidays, loan products, fees, categories, locations, drawers (SRS §8.4)."""
from sqlalchemy import BigInteger, Boolean, Index, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY

from app.core.db import Base, CreatedMixin, IdMixin
from app.models.common import *  # noqa: F403

PRODUCT_STATUSES = ("DRAFT", "PENDING_APPROVAL", "ACTIVE", "RETIRED", "REJECTED")


class Setting(IdMixin, CreatedMixin, Base):
    """Versioned key/value configuration. Business-policy keys require POLICY_CHANGE approval (FR-CFG-010)."""
    __tablename__ = "settings"
    branch_id: Mapped[uuid.UUID | None] = uuid_fk("branches.id", nullable=True)
    key: Mapped[str] = mapped_column(String(80))
    value: Mapped[dict | list | str | int | bool | None] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))   # UNCONFIGURED | DRAFT | PENDING_APPROVAL | ACTIVE | RETIRED | REJECTED
    effective_from: Mapped[date | None] = mapped_column(Date)
    legal_review_reference: Mapped[str | None] = mapped_column(Text)
    change_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    approved_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approval_request_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    __table_args__ = (
        UniqueConstraint("branch_id", "key", "version", name="uq_settings_key_version"),
        enum_check("status", ("UNCONFIGURED", "DRAFT", "PENDING_APPROVAL", "ACTIVE", "RETIRED", "REJECTED"), "ck_settings_status"),
        Index("ix_settings_key_status", "key", "status"),
    )


class NumberingSequence(IdMixin, Base):
    __tablename__ = "numbering_sequences"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    sequence_key: Mapped[str] = mapped_column(String(40))
    period_key: Mapped[str] = mapped_column(String(10))
    next_value: Mapped[int] = mapped_column(BigInteger, default=1)
    __table_args__ = (UniqueConstraint("branch_id", "sequence_key", "period_key", name="uq_numbering"),)


class Holiday(IdMixin, Base):
    __tablename__ = "holidays"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    date: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(200))
    __table_args__ = (UniqueConstraint("branch_id", "date", name="uq_holiday"),)


class LoanProduct(IdMixin, CreatedMixin, Base):
    __tablename__ = "loan_products"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    code: Mapped[str] = mapped_column(String(30))
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    currency: Mapped[str] = mapped_column(String(3))
    interest_method: Mapped[str] = mapped_column(String(2))
    rate: Mapped[Decimal] = mapped_column(RATE)
    rate_unit: Mapped[str] = mapped_column(String(12))
    day_count_basis: Mapped[str | None] = mapped_column(String(12))
    period_type: Mapped[str | None] = mapped_column(String(16))
    period_days: Mapped[int | None] = mapped_column(Integer)
    min_charge_days: Mapped[int] = mapped_column(Integer)
    term_length: Mapped[int] = mapped_column(Integer)
    term_unit: Mapped[str] = mapped_column(String(6))
    maturity_adjustment: Mapped[str] = mapped_column(String(30))
    grace_days: Mapped[int] = mapped_column(Integer)
    interest_accrual_end: Mapped[str] = mapped_column(String(12))
    flat_post_maturity: Mapped[str | None] = mapped_column(String(20))
    overdue_rule: Mapped[dict] = mapped_column(JSONB)
    early_redemption_rule: Mapped[str] = mapped_column(String(20))
    renewal_rule: Mapped[dict] = mapped_column(JSONB)
    allocation_order: Mapped[list[str]] = mapped_column(ARRAY(String(12)))
    rounding_mode: Mapped[str] = mapped_column(String(10))
    cash_rounding_unit: Mapped[Decimal | None] = mapped_column(MONEY)
    min_principal: Mapped[Decimal] = mapped_column(MONEY)
    max_principal: Mapped[Decimal] = mapped_column(MONEY)
    max_ltv: Mapped[Decimal] = mapped_column(Numeric(7, 4))          # fraction, e.g. 0.7000
    partial_payment_allowed: Mapped[bool] = mapped_column(Boolean)
    min_partial_payment: Mapped[Decimal | None] = mapped_column(MONEY)
    charges_only_payment_allowed: Mapped[bool] = mapped_column(Boolean)
    overpayment_credit_allowed: Mapped[bool] = mapped_column(Boolean)
    legal_review_reference: Mapped[str | None] = mapped_column(Text)
    is_illustrative: Mapped[bool] = mapped_column(Boolean, default=False)
    effective_from: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    approved_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approval_request_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    __table_args__ = (
        UniqueConstraint("code", "version", name="uq_product_code_version"),
        enum_check("status", PRODUCT_STATUSES, "ck_product_status"),
        enum_check("interest_method", ("M1", "M2", "M3", "M4"), "ck_product_method"),
        CheckConstraint("rate >= 0", name="ck_product_rate"),
        CheckConstraint("min_principal > 0 AND max_principal >= min_principal", name="ck_product_principal"),
        CheckConstraint("max_ltv > 0", name="ck_product_ltv"),
        CheckConstraint("term_length > 0 AND grace_days >= 0 AND min_charge_days >= 0", name="ck_product_terms"),
        Index("uq_product_one_active", "code", unique=True, postgresql_where=text("status = 'ACTIVE'")),
    )


class ProductFee(IdMixin, Base):
    __tablename__ = "product_fees"
    loan_product_id: Mapped[uuid.UUID] = uuid_fk("loan_products.id", index=True)
    fee_code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    trigger: Mapped[str] = mapped_column(String(20))
    calc_type: Mapped[str] = mapped_column(String(20))
    value: Mapped[Decimal] = mapped_column(Numeric(18, 8), default=0)
    tiers: Mapped[list] = mapped_column(JSONB, default=list)
    min_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    max_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    deduct_from_disbursement: Mapped[bool] = mapped_column(Boolean, default=False)
    waivable: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (
        enum_check("trigger", ("ORIGINATION", "RENEWAL", "LOST_TICKET", "STORAGE_PERIOD", "REPRINT", "OTHER"), "ck_fee_trigger"),
        enum_check("calc_type", ("FIXED", "PERCENT_PRINCIPAL", "TIERED"), "ck_fee_calc"),
        UniqueConstraint("loan_product_id", "fee_code", name="uq_product_fee_code"),
    )


class ItemCategory(IdMixin, CreatedMixin, Base):
    __tablename__ = "item_categories"
    parent_id: Mapped[uuid.UUID | None] = uuid_fk("item_categories.id", nullable=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name_en: Mapped[str] = mapped_column(String(200))
    name_km: Mapped[str | None] = mapped_column(String(200))
    # [{"key": "karat", "label": "Karat", "type": "number|text|select|boolean", "required": true, "options": [...], "unit": "g"}]
    attribute_schema: Mapped[list] = mapped_column(JSONB, default=list)
    condition_checklist: Mapped[list] = mapped_column(JSONB, default=list)
    max_ltv: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    min_photos: Mapped[int] = mapped_column(Integer, default=0)
    is_illustrative: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class StorageLocation(IdMixin, CreatedMixin, Base):
    __tablename__ = "storage_locations"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    parent_id: Mapped[uuid.UUID | None] = uuid_fk("storage_locations.id", nullable=True)
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(10))
    capacity: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("branch_id", "code", name="uq_location_code"),
                      enum_check("type", ("VAULT", "SAFE", "SHELF", "BIN"), "ck_location_type"))


class CashDrawer(IdMixin, CreatedMixin, Base):
    __tablename__ = "cash_drawers"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(100))
    currency: Mapped[str] = mapped_column(String(3))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("branch_id", "code", name="uq_drawer_code"),)


class DocumentTemplate(IdMixin, CreatedMixin, Base):
    __tablename__ = "document_templates"
    doc_type: Mapped[str] = mapped_column(String(30))
    language: Mapped[str] = mapped_column(String(2))
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    legal_text: Mapped[str] = mapped_column(Text, default="")   # owner-supplied block, escaped on render
    footer_text: Mapped[str] = mapped_column(Text, default="")
    logo_file_id: Mapped[uuid.UUID | None] = uuid_fk("stored_files.id", nullable=True)     # PNG/JPEG, FR-DOC-001
    status: Mapped[str] = mapped_column(String(12), default="DRAFT")   # DRAFT | ACTIVE | RETIRED
    created_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    activated_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("doc_type", "language", "version", name="uq_template_version"),
                      Index("uq_template_active", "doc_type", "language", unique=True, postgresql_where=text("status = 'ACTIVE'")))
