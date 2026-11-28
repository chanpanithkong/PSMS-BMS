"""document template logo (FR-DOC-001)

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("document_templates", sa.Column("logo_file_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_template_logo", "document_templates", "stored_files", ["logo_file_id"], ["id"],
                          ondelete="RESTRICT")


def downgrade():
    op.drop_constraint("fk_template_logo", "document_templates", type_="foreignkey")
    op.drop_column("document_templates", "logo_file_id")
