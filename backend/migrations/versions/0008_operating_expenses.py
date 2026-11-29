"""petty-cash operating expenses (FR-CSH-006)

Adds operating_expenses, the EXPENSE approval type, and the expense.record / expense.approve permissions granted to
the existing system roles (the seed only grants defaults when a role is first created).

Revision ID: 0008
Revises: 0007
"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TYPES = ("LOAN_LIMIT", "CONTRACT_AMENDMENT", "PAYMENT_REVERSAL", "REFUND", "FEE_WAIVER", "CASH_DIFFERENCE", "CASH_TRANSFER",
         "EXCEPTION_RELEASE", "FORFEITURE", "DISPOSAL", "POLICY_CHANGE", "SESSION_REOPEN", "RENEWAL_EXCEPTION",
         "CUSTOMER_OVERRIDE", "VALUATION_EXCEPTION", "RELEASE_REVERSAL", "PAYMENT_ARRANGEMENT")
PERMS = {"expense.record": ("CSH", "Record petty-cash operating expenses from own session", False, ("CASHIER", "MANAGER")),
         "expense.approve": ("CSH", "Approve operating expenses above threshold (EXPENSE)", True, ("MANAGER", "OWNER"))}


def _types(extra=()):
    return "request_type IN (" + ", ".join(f"'{t}'" for t in TYPES + tuple(extra)) + ")"


def upgrade():
    op.drop_constraint("ck_approval_type", "approval_requests", type_="check")
    op.create_check_constraint("ck_approval_type", "approval_requests", _types(("EXPENSE",)))
    op.create_table(
        "operating_expenses",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("branch_id", sa.UUID(), nullable=False),
        sa.Column("expense_number", sa.String(30), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("category_code", sa.String(30), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("payee", sa.String(200), nullable=True),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("receipt_reference", sa.String(100), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("approval_request_id", sa.UUID(), nullable=True),
        sa.Column("cash_movement_id", sa.BigInteger(), nullable=True),
        sa.Column("recorded_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["session_id"], ["cashier_sessions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["approval_request_id"], ["approval_requests.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["cash_movement_id"], ["cash_movements.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["recorded_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("expense_number"),
        sa.CheckConstraint("amount > 0", name="ck_expense_amount"),
        sa.CheckConstraint("status IN ('PENDING_APPROVAL', 'POSTED', 'REJECTED', 'CANCELLED')", name="ck_expense_status"),
        sa.CheckConstraint("status <> 'POSTED' OR cash_movement_id IS NOT NULL", name="ck_expense_posted_has_movement"),
    )
    op.create_index("ix_expense_branch_date", "operating_expenses", ["branch_id", "business_date"])
    conn = op.get_bind()
    for code, (module, desc, sensitive, roles) in PERMS.items():
        pid = conn.execute(sa.text("SELECT id FROM permissions WHERE code = :c"), {"c": code}).scalar()
        if pid is None:
            pid = uuid.uuid4()
            conn.execute(sa.text("INSERT INTO permissions (id, code, module, description, is_sensitive) VALUES (:i, :c, :m, :d, :s)"),
                         {"i": pid, "c": code, "m": module, "d": desc, "s": sensitive})
        conn.execute(sa.text("INSERT INTO role_permissions (role_id, permission_id, reason) SELECT r.id, :p, "
                             "'Migration 0008: SRS proposed default' FROM roles r WHERE r.code = ANY(:roles) AND r.is_system "
                             "ON CONFLICT DO NOTHING"), {"p": pid, "roles": list(roles)})


def downgrade():
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code IN "
                         "('expense.record', 'expense.approve'))"))
    conn.execute(sa.text("DELETE FROM permissions WHERE code IN ('expense.record', 'expense.approve')"))
    op.drop_index("ix_expense_branch_date", table_name="operating_expenses")
    op.drop_table("operating_expenses")
    # approval decisions are immutable (trigger); a schema downgrade is the one place EXPENSE history may be removed
    conn.execute(sa.text("ALTER TABLE approval_decisions DISABLE TRIGGER trg_approval_decisions_immutable"))
    conn.execute(sa.text("DELETE FROM approval_decisions WHERE request_id IN (SELECT id FROM approval_requests WHERE request_type = 'EXPENSE')"))
    conn.execute(sa.text("ALTER TABLE approval_decisions ENABLE TRIGGER trg_approval_decisions_immutable"))
    conn.execute(sa.text("UPDATE notifications SET link = NULL WHERE link = '/cashier/expenses'"))
    conn.execute(sa.text("DELETE FROM approval_requests WHERE request_type = 'EXPENSE'"))
    op.drop_constraint("ck_approval_type", "approval_requests", type_="check")
    op.create_check_constraint("ck_approval_type", "approval_requests", _types())
