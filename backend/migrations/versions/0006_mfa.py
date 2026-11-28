"""TOTP multi-factor authentication (FR-AUTH-010)

Secrets are encrypted with the field-encryption key; recovery codes are stored only as keyed hashes.

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("mfa_secret_enc", sa.LargeBinary(), nullable=True))
    op.add_column("users", sa.Column("mfa_pending_secret_enc", sa.LargeBinary(), nullable=True))
    op.add_column("users", sa.Column("mfa_enabled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("mfa_last_step", sa.BigInteger(), nullable=True))
    op.add_column("users", sa.Column("mfa_recovery_hashes", postgresql.JSONB(), nullable=False, server_default="[]"))


def downgrade():
    for col in ("mfa_recovery_hashes", "mfa_last_step", "mfa_enabled_at", "mfa_pending_secret_enc", "mfa_secret_enc"):
        op.drop_column("users", col)
