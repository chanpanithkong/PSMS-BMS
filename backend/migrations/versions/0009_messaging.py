"""outgoing email/SMS and self-service password reset (FR-DOC-009, FR-MAT-003, FR-AUTH-004)

Adds outbound_messages (queue and delivery log), password_reset_tokens (hashed, single-use, time-limited) and the
document.send / message.view permissions granted to the existing system roles.

Revision ID: 0009
Revises: 0008
"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

PERMS = {"document.send": ("DOC", "Email or text documents to the customer", False, ("LOAN_OFFICER", "CASHIER", "MANAGER")),
         "message.view": ("DOC", "View the outgoing email/SMS log", False, ("SYSADMIN", "OWNER", "MANAGER", "AUDITOR"))}


def upgrade():
    op.create_table(
        "outbound_messages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("branch_id", sa.UUID(), nullable=True),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column("purpose", sa.String(40), nullable=False),
        sa.Column("recipient", sa.String(200), nullable=False),
        sa.Column("subject", sa.String(300), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("language", sa.String(2), nullable=False, server_default="en"),
        sa.Column("customer_id", sa.UUID(), nullable=True),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("contract_id", sa.UUID(), nullable=True),
        sa.Column("document_id", sa.UUID(), nullable=True),
        sa.Column("attachment_file_id", sa.UUID(), nullable=True),
        sa.Column("dedupe_key", sa.String(200), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="QUEUED"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("run_after", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("provider_reference", sa.String(200), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("queued_by", sa.UUID(), nullable=True),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["contract_id"], ["pawn_contracts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["document_id"], ["document_records.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["attachment_file_id"], ["stored_files.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["queued_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dedupe_key", name="uq_outbound_dedupe"),
        sa.CheckConstraint("channel IN ('EMAIL', 'SMS')", name="ck_outbound_channel"),
        sa.CheckConstraint("status IN ('QUEUED', 'SENT', 'FAILED')", name="ck_outbound_status"),
    )
    op.create_index("ix_outbound_customer_id", "outbound_messages", ["customer_id"])
    op.create_index("ix_outbound_contract_id", "outbound_messages", ["contract_id"])
    op.create_index("ix_outbound_queue", "outbound_messages", ["status", "run_after"])
    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requested_ip", sa.String(64), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_reset_token_hash"),
    )
    op.create_index("ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"])
    conn = op.get_bind()
    for code, (module, desc, sensitive, roles) in PERMS.items():
        pid = conn.execute(sa.text("SELECT id FROM permissions WHERE code = :c"), {"c": code}).scalar()
        if pid is None:
            pid = uuid.uuid4()
            conn.execute(sa.text("INSERT INTO permissions (id, code, module, description, is_sensitive) VALUES (:i, :c, :m, :d, :s)"),
                         {"i": pid, "c": code, "m": module, "d": desc, "s": sensitive})
        conn.execute(sa.text("INSERT INTO role_permissions (role_id, permission_id, reason) SELECT r.id, :p, "
                             "'Migration 0009: SRS proposed default' FROM roles r WHERE r.code = ANY(:roles) AND r.is_system "
                             "ON CONFLICT DO NOTHING"), {"p": pid, "roles": list(roles)})


def downgrade():
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code IN "
                         "('document.send', 'message.view'))"))
    conn.execute(sa.text("DELETE FROM permissions WHERE code IN ('document.send', 'message.view')"))
    op.drop_index("ix_password_reset_tokens_user_id", table_name="password_reset_tokens")
    op.drop_table("password_reset_tokens")
    op.drop_index("ix_outbound_queue", table_name="outbound_messages")
    op.drop_index("ix_outbound_contract_id", table_name="outbound_messages")
    op.drop_index("ix_outbound_customer_id", table_name="outbound_messages")
    op.drop_table("outbound_messages")
