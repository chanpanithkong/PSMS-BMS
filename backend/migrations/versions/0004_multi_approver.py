"""multi-approver approval rules (FR-CFG-005)

Each request records how many distinct approvers it needs, fixed when it is raised from the policy
`approval.multi_approver_rules`. Every approval is kept as an immutable row in approval_decisions; the request
executes only when the required number of different eligible users have approved.

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("approval_requests", sa.Column("required_approvals", sa.Integer(), nullable=False, server_default="1"))
    op.create_check_constraint("ck_approval_required_count", "approval_requests", "required_approvals BETWEEN 1 AND 5")
    op.create_table(
        "approval_decisions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["request_id"], ["approval_requests.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("request_id", "user_id", name="uq_approval_decision_user"),
        sa.UniqueConstraint("request_id", "sequence", name="uq_approval_decision_seq"),
    )
    op.create_index("ix_approval_decisions_request_id", "approval_decisions", ["request_id"])
    op.execute("CREATE TRIGGER trg_approval_decisions_immutable BEFORE UPDATE OR DELETE ON approval_decisions "
               "FOR EACH ROW EXECUTE FUNCTION psms_guard_immutable()")


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS trg_approval_decisions_immutable ON approval_decisions")
    op.drop_index("ix_approval_decisions_request_id", table_name="approval_decisions")
    op.drop_table("approval_decisions")
    op.drop_constraint("ck_approval_required_count", "approval_requests", type_="check")
    op.drop_column("approval_requests", "required_approvals")
