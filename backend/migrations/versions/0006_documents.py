from alembic import op
from models import DocumentRecord

revision = "0006"
down_revision = "0005"


def upgrade():
    DocumentRecord.__table__.create(op.get_bind())
    op.create_index("ix_documents_branch_contract", "document_records", ["branch_id", "contract_id"])
    op.execute("""
        CREATE FUNCTION prevent_document_changes() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Issued documents are immutable';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER document_immutable BEFORE UPDATE OR DELETE ON document_records
        FOR EACH ROW EXECUTE FUNCTION prevent_document_changes()
    """)


def downgrade():
    DocumentRecord.__table__.drop(op.get_bind())
    op.execute("DROP FUNCTION prevent_document_changes()")
