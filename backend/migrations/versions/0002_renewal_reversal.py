"""renewal reversal marker (FR-PAY-011 for renewal payments)

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("contract_renewals", sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("contract_renewals", "reversed_at")
