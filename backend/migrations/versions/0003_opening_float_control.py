"""opening float control (FR-CSH-001 AC2, FR-CSH-002)

Adds PENDING_OPENING (awaiting second-user confirmation or difference approval) and CANCELLED (an opening that was
abandoned before any transaction) to cashier session statuses, and records the reference amount, the confirming
user and the approval for any opening difference.

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

OLD = "status IN ('OPEN', 'PENDING_APPROVAL', 'CLOSED', 'REOPENED')"
NEW = "status IN ('OPEN', 'PENDING_APPROVAL', 'CLOSED', 'REOPENED', 'PENDING_OPENING', 'CANCELLED')"


def upgrade():
    op.drop_constraint("ck_session_status", "cashier_sessions", type_="check")
    op.create_check_constraint("ck_session_status", "cashier_sessions", NEW)
    op.add_column("cashier_sessions", sa.Column("opening_expected_amount", sa.Numeric(18, 4), nullable=True))
    op.add_column("cashier_sessions", sa.Column("opening_reference_session_id", sa.UUID(), nullable=True))
    op.add_column("cashier_sessions", sa.Column("opening_confirmed_by", sa.UUID(), nullable=True))
    op.add_column("cashier_sessions", sa.Column("opening_confirmed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("cashier_sessions", sa.Column("opening_confirmed_amount", sa.Numeric(18, 4), nullable=True))
    op.add_column("cashier_sessions", sa.Column("opening_approval_request_id", sa.UUID(), nullable=True))
    op.add_column("cashier_sessions", sa.Column("opening_note", sa.Text(), nullable=True))
    op.create_foreign_key("fk_session_opening_ref", "cashier_sessions", "cashier_sessions",
                          ["opening_reference_session_id"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_session_opening_confirmer", "cashier_sessions", "users",
                          ["opening_confirmed_by"], ["id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_session_opening_approval", "cashier_sessions", "approval_requests",
                          ["opening_approval_request_id"], ["id"], ondelete="RESTRICT")
    op.create_check_constraint("ck_session_opening_dual", "cashier_sessions",
                               "opening_confirmed_by IS NULL OR opening_confirmed_by <> cashier_id")


def downgrade():
    op.drop_constraint("ck_session_opening_dual", "cashier_sessions", type_="check")
    for fk in ("fk_session_opening_approval", "fk_session_opening_confirmer", "fk_session_opening_ref"):
        op.drop_constraint(fk, "cashier_sessions", type_="foreignkey")
    for col in ("opening_note", "opening_approval_request_id", "opening_confirmed_amount", "opening_confirmed_at",
                "opening_confirmed_by", "opening_reference_session_id", "opening_expected_amount"):
        op.drop_column("cashier_sessions", col)
    op.execute("UPDATE cashier_sessions SET status = 'CLOSED' WHERE status IN ('PENDING_OPENING', 'CANCELLED')")
    op.drop_constraint("ck_session_status", "cashier_sessions", type_="check")
    op.create_check_constraint("ck_session_status", "cashier_sessions", OLD)
