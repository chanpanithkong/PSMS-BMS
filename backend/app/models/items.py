"""Pawn items, appraisals, photos, custody movements, incidents, stock counts (SRS §8.6)."""
from sqlalchemy import BigInteger, Boolean, Index, UniqueConstraint

from app.core.db import Base, CreatedMixin, IdMixin
from app.models.common import *  # noqa: F403

ITEM_STATUSES = ("DRAFT", "IN_CUSTODY", "RELEASE_PENDING", "RELEASED", "FORFEITED", "DISPOSAL_APPROVED", "DISPOSED",
                 "MISSING", "DAMAGED", "RETURNED")
MOVEMENT_TYPES = ("INTAKE", "TRANSFER", "RETRIEVE", "RETURN_TO_LOCATION", "RELEASE", "FORFEIT", "DISPOSAL_HANDOVER",
                  "COUNT_CORRECTION", "INCIDENT", "RELEASE_REVERSAL")


class PawnItem(IdMixin, CreatedMixin, Base):
    __tablename__ = "pawn_items"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    item_number: Mapped[str] = mapped_column(String(30), unique=True)
    customer_id: Mapped[uuid.UUID] = uuid_fk("customers.id", index=True)
    category_id: Mapped[uuid.UUID] = uuid_fk("item_categories.id")
    description: Mapped[str] = mapped_column(Text)
    brand: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    serial_number: Mapped[str | None] = mapped_column(String(100), index=True)
    serial_duplicate_reason: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    attributes: Mapped[dict] = mapped_column(JSONB, default=dict)
    identifying_marks: Mapped[str | None] = mapped_column(Text)
    condition_grade: Mapped[str] = mapped_column(String(20))
    condition_notes: Mapped[str | None] = mapped_column(Text)
    checklist: Mapped[dict] = mapped_column(JSONB, default=dict)
    accessories: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(String(3))
    market_value: Mapped[Decimal] = mapped_column(MONEY)
    assessed_value: Mapped[Decimal] = mapped_column(MONEY)
    valuation_basis: Mapped[str] = mapped_column(Text)
    valuation_date: Mapped[date] = mapped_column(Date)
    valuation_approval_id: Mapped[uuid.UUID | None] = uuid_fk("approval_requests.id", nullable=True)
    appraised_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    appraised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    current_location_id: Mapped[uuid.UUID | None] = uuid_fk("storage_locations.id", nullable=True)
    seal_number: Mapped[str | None] = mapped_column(String(50))
    intake_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        enum_check("status", ITEM_STATUSES, "ck_item_status"),
        CheckConstraint("market_value >= 0 AND assessed_value >= 0", name="ck_item_values"),
        CheckConstraint("quantity > 0", name="ck_item_qty"),
        Index("ix_items_branch_status", "branch_id", "status"),
        Index("ix_items_location", "current_location_id"),
    )


class ItemAppraisal(IdMixin, CreatedMixin, Base):
    """Appraisal history; original intake appraisal is never altered (FR-ITM-004, FR-REN-007)."""
    __tablename__ = "item_appraisals"
    item_id: Mapped[uuid.UUID] = uuid_fk("pawn_items.id", index=True)
    stage: Mapped[str] = mapped_column(String(20))   # INTAKE | REAPPRAISAL | OBSERVATION
    condition_grade: Mapped[str | None] = mapped_column(String(20))
    condition_notes: Mapped[str | None] = mapped_column(Text)
    market_value: Mapped[Decimal | None] = mapped_column(MONEY)
    assessed_value: Mapped[Decimal | None] = mapped_column(MONEY)
    valuation_basis: Mapped[str | None] = mapped_column(Text)
    attributes: Mapped[dict] = mapped_column(JSONB, default=dict)
    appraised_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    contract_id: Mapped[uuid.UUID | None] = uuid_fk("pawn_contracts.id", nullable=True)   # REAPPRAISAL for renewal
    business_date: Mapped[date | None] = mapped_column(Date)


class ItemPhoto(IdMixin, Base):
    __tablename__ = "item_photos"
    item_id: Mapped[uuid.UUID] = uuid_fk("pawn_items.id", index=True)
    file_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stored_files.id", ondelete="RESTRICT"), unique=True)
    stage: Mapped[str] = mapped_column(String(10))
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    taken_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    __table_args__ = (enum_check("stage", ("INTAKE", "CUSTODY", "RELEASE", "INCIDENT", "DISPOSAL"), "ck_photo_stage"),)


class ItemMovement(Base):
    """Append-only custody trail (BR-ITM-005)."""
    __tablename__ = "item_movements"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    item_id: Mapped[uuid.UUID] = uuid_fk("pawn_items.id")
    movement_type: Mapped[str] = mapped_column(String(20))
    from_location_id: Mapped[uuid.UUID | None] = uuid_fk("storage_locations.id", nullable=True)
    to_location_id: Mapped[uuid.UUID | None] = uuid_fk("storage_locations.id", nullable=True)
    status_before: Mapped[str | None] = mapped_column(String(20))
    status_after: Mapped[str | None] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(Text)
    reference_type: Mapped[str | None] = mapped_column(String(30))
    reference_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    performed_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    confirmed_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (enum_check("movement_type", MOVEMENT_TYPES, "ck_movement_type"),
                      Index("ix_movements_item_time", "item_id", "occurred_at"))


class ItemIncident(IdMixin, CreatedMixin, Base):
    __tablename__ = "item_incidents"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    item_id: Mapped[uuid.UUID] = uuid_fk("pawn_items.id", index=True)
    type: Mapped[str] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="OPEN")
    customer_notified: Mapped[bool] = mapped_column(Boolean, default=False)
    investigation_notes: Mapped[str | None] = mapped_column(Text)
    resolution: Mapped[str | None] = mapped_column(String(30))
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    item_status_before: Mapped[str | None] = mapped_column(String(20))
    stock_count_id: Mapped[uuid.UUID | None] = uuid_fk("stock_counts.id", nullable=True)
    reported_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    resolved_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (enum_check("type", ("MISSING", "DAMAGED", "FOUND", "OTHER"), "ck_incident_type"),
                      enum_check("status", ("OPEN", "RESOLVED"), "ck_incident_status"))


class StockCount(IdMixin, CreatedMixin, Base):
    __tablename__ = "stock_counts"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    count_number: Mapped[str] = mapped_column(String(30), unique=True)
    scope: Mapped[str] = mapped_column(String(10))
    location_id: Mapped[uuid.UUID | None] = uuid_fk("storage_locations.id", nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="OPEN")
    expected_snapshot: Mapped[list] = mapped_column(JSONB, default=list)   # [{item_id, item_number, location_id}]
    opened_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    submitted_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    variance_summary: Mapped[dict | None] = mapped_column(JSONB)
    __table_args__ = (enum_check("scope", ("ALL", "LOCATION"), "ck_count_scope"),
                      enum_check("status", ("OPEN", "SUBMITTED", "CLOSED"), "ck_count_status"))


class StockCountLine(IdMixin, Base):
    __tablename__ = "stock_count_lines"
    count_id: Mapped[uuid.UUID] = uuid_fk("stock_counts.id", index=True)
    item_id: Mapped[uuid.UUID | None] = uuid_fk("pawn_items.id", nullable=True)
    scanned_code: Mapped[str | None] = mapped_column(String(60))
    expected_location_id: Mapped[uuid.UUID | None] = uuid_fk("storage_locations.id", nullable=True)
    found_location_id: Mapped[uuid.UUID | None] = uuid_fk("storage_locations.id", nullable=True)
    result: Mapped[str] = mapped_column(String(16))
    recorded_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (enum_check("result", ("FOUND", "MISSING", "UNEXPECTED", "WRONG_LOCATION"), "ck_count_result"),
                      UniqueConstraint("count_id", "item_id", name="uq_count_item"))
