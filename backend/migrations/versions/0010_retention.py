"""data retention and anonymisation (NFR-PRIV-004)

Adds customers.anonymised_at, the DATA_RETENTION approval type and the privacy.retention.request /
privacy.retention.approve permissions granted to the existing system roles.

Revision ID: 0010
Revises: 0009
"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

TYPES = ("LOAN_LIMIT", "CONTRACT_AMENDMENT", "PAYMENT_REVERSAL", "REFUND", "FEE_WAIVER", "CASH_DIFFERENCE", "CASH_TRANSFER",
         "EXCEPTION_RELEASE", "FORFEITURE", "DISPOSAL", "POLICY_CHANGE", "SESSION_REOPEN", "RENEWAL_EXCEPTION",
         "CUSTOMER_OVERRIDE", "VALUATION_EXCEPTION", "RELEASE_REVERSAL", "PAYMENT_ARRANGEMENT", "EXPENSE")
PERMS = {"privacy.retention.request": ("CFG", "Preview and request a retention (anonymisation) run", True, ("MANAGER", "SYSADMIN")),
         "privacy.retention.approve": ("CFG", "Approve retention runs (DATA_RETENTION)", True, ("OWNER",))}


def _types(extra=()):
    return "request_type IN (" + ", ".join(f"'{t}'" for t in TYPES + tuple(extra)) + ")"


def upgrade():
    op.add_column("customers", sa.Column("anonymised_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint("ck_approval_type", "approval_requests", type_="check")
    op.create_check_constraint("ck_approval_type", "approval_requests", _types(("DATA_RETENTION",)))
    conn = op.get_bind()
    for code, (module, desc, sensitive, roles) in PERMS.items():
        pid = conn.execute(sa.text("SELECT id FROM permissions WHERE code = :c"), {"c": code}).scalar()
        if pid is None:
            pid = uuid.uuid4()
            conn.execute(sa.text("INSERT INTO permissions (id, code, module, description, is_sensitive) VALUES (:i, :c, :m, :d, :s)"),
                         {"i": pid, "c": code, "m": module, "d": desc, "s": sensitive})
        conn.execute(sa.text("INSERT INTO role_permissions (role_id, permission_id, reason) SELECT r.id, :p, "
                             "'Migration 0010: SRS proposed default' FROM roles r WHERE r.code = ANY(:roles) AND r.is_system "
                             "ON CONFLICT DO NOTHING"), {"p": pid, "roles": list(roles)})


def downgrade():
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code IN "
                         "('privacy.retention.request', 'privacy.retention.approve'))"))
    conn.execute(sa.text("DELETE FROM permissions WHERE code IN ('privacy.retention.request', 'privacy.retention.approve')"))
    conn.execute(sa.text("ALTER TABLE approval_decisions DISABLE TRIGGER trg_approval_decisions_immutable"))
    conn.execute(sa.text("DELETE FROM approval_decisions WHERE request_id IN (SELECT id FROM approval_requests WHERE request_type = 'DATA_RETENTION')"))
    conn.execute(sa.text("ALTER TABLE approval_decisions ENABLE TRIGGER trg_approval_decisions_immutable"))
    conn.execute(sa.text("DELETE FROM notifications WHERE link = '/settings/retention'"))
    conn.execute(sa.text("DELETE FROM approval_requests WHERE request_type = 'DATA_RETENTION'"))
    op.drop_constraint("ck_approval_type", "approval_requests", type_="check")
    op.create_check_constraint("ck_approval_type", "approval_requests", _types())
    op.drop_column("customers", "anonymised_at")
