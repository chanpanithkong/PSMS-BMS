"""re-appraisal on renewal (FR-REN-007)

Links a REAPPRAISAL appraisal to the contract it was made for and records its business date, so a renewal can tell
whether every item was re-appraised during the current term. Original appraisal rows are never changed.

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("item_appraisals", sa.Column("contract_id", sa.UUID(), nullable=True))
    op.add_column("item_appraisals", sa.Column("business_date", sa.Date(), nullable=True))
    op.create_foreign_key("fk_appraisal_contract", "item_appraisals", "pawn_contracts", ["contract_id"], ["id"],
                          ondelete="RESTRICT")
    op.create_index("ix_appraisal_contract", "item_appraisals", ["contract_id", "item_id"])


def downgrade():
    op.drop_index("ix_appraisal_contract", table_name="item_appraisals")
    op.drop_constraint("fk_appraisal_contract", "item_appraisals", type_="foreignkey")
    op.drop_column("item_appraisals", "business_date")
    op.drop_column("item_appraisals", "contract_id")
