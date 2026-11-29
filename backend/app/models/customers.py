"""Customers, identifications, contacts, documents, contact logs, stored files (SRS §8.5)."""
from sqlalchemy import BigInteger, Boolean, Index, LargeBinary, UniqueConstraint, text

from app.core.db import Base, CreatedMixin, IdMixin
from app.models.common import *  # noqa: F403

CUSTOMER_STATUSES = ("ACTIVE", "RESTRICTED", "BLOCKED", "INACTIVE", "DECEASED")


class StoredFile(IdMixin, Base):
    __tablename__ = "stored_files"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    storage_key: Mapped[str] = mapped_column(String(200), unique=True)
    original_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Customer(IdMixin, CreatedMixin, Base):
    __tablename__ = "customers"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    customer_number: Mapped[str] = mapped_column(String(30), unique=True)
    full_name_en: Mapped[str] = mapped_column(String(200))
    full_name_km: Mapped[str | None] = mapped_column(String(200))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    gender: Mapped[str | None] = mapped_column(String(20))
    nationality: Mapped[str | None] = mapped_column(String(60))
    address: Mapped[str | None] = mapped_column(Text)
    occupation: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    preferred_language: Mapped[str] = mapped_column(String(2), default="en")
    status: Mapped[str] = mapped_column(String(12), default="ACTIVE")
    status_reason: Mapped[str | None] = mapped_column(Text)
    photo_file_id: Mapped[uuid.UUID | None] = uuid_fk("stored_files.id", nullable=True)
    anonymised_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))   # NFR-PRIV-004
    created_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        enum_check("status", CUSTOMER_STATUSES, "ck_customer_status"),
        Index("ix_customers_branch_status", "branch_id", "status"),
        Index("ix_customers_name_trgm", "full_name_en", postgresql_using="gin", postgresql_ops={"full_name_en": "gin_trgm_ops"}),
        Index("ix_customers_name_km_trgm", "full_name_km", postgresql_using="gin", postgresql_ops={"full_name_km": "gin_trgm_ops"}),
    )


class CustomerIdentification(IdMixin, CreatedMixin, Base):
    __tablename__ = "customer_identifications"
    customer_id: Mapped[uuid.UUID] = uuid_fk("customers.id", index=True)
    id_type: Mapped[str] = mapped_column(String(40))
    id_number_enc: Mapped[bytes] = mapped_column(LargeBinary)
    id_number_hash: Mapped[str] = mapped_column(String(64))
    id_last4: Mapped[str] = mapped_column(String(4))
    issuer: Mapped[str | None] = mapped_column(String(120))
    issue_date: Mapped[date | None] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    verified_by: Mapped[uuid.UUID | None] = uuid_fk("users.id", nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verification_method: Mapped[str | None] = mapped_column(String(60))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_override_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = uuid_fk("users.id")
    # Uniqueness per type is enforced unless an approved override exists (BR-CUS-004): partial unique index.
    __table_args__ = (
        Index("uq_ident_type_hash", "id_type", "id_number_hash", unique=True,
              postgresql_where=text("duplicate_override_reason IS NULL")),
        Index("ix_ident_hash", "id_number_hash"),
    )


class CustomerContact(IdMixin, CreatedMixin, Base):
    __tablename__ = "customer_contacts"
    customer_id: Mapped[uuid.UUID] = uuid_fk("customers.id", index=True)
    type: Mapped[str] = mapped_column(String(10))
    value: Mapped[str] = mapped_column(String(200))
    value_normalised: Mapped[str] = mapped_column(String(200), index=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_sms: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_email: Mapped[bool] = mapped_column(Boolean, default=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        enum_check("type", ("MOBILE", "PHONE", "EMAIL", "OTHER"), "ck_contact_type"),
        Index("uq_contact_primary_mobile", "customer_id", unique=True,
              postgresql_where=text("is_primary AND type = 'MOBILE' AND valid_to IS NULL")),
    )


class CustomerDocument(IdMixin, CreatedMixin, Base):
    __tablename__ = "customer_documents"
    customer_id: Mapped[uuid.UUID] = uuid_fk("customers.id", index=True)
    file_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("stored_files.id", ondelete="RESTRICT"), unique=True)
    doc_type: Mapped[str] = mapped_column(String(40))
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=True)
    retention_category: Mapped[str | None] = mapped_column(String(40))
    uploaded_by: Mapped[uuid.UUID] = uuid_fk("users.id")


class ContactLog(IdMixin, Base):
    __tablename__ = "contact_logs"
    branch_id: Mapped[uuid.UUID] = uuid_fk("branches.id")
    contract_id: Mapped[uuid.UUID | None] = uuid_fk("pawn_contracts.id", nullable=True, index=True)
    customer_id: Mapped[uuid.UUID] = uuid_fk("customers.id", index=True)
    channel: Mapped[str] = mapped_column(String(20))
    outcome: Mapped[str] = mapped_column(String(40))
    notes: Mapped[str | None] = mapped_column(Text)
    contacted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user_id: Mapped[uuid.UUID] = uuid_fk("users.id")
    __table_args__ = (enum_check("channel", ("PHONE", "SMS", "VISIT", "LETTER", "EMAIL", "OTHER"), "ck_contact_channel"),)
