from alembic import op
from models import CustomerIdentification, ItemAppraisal, PrintTemplate

revision = "0007"
down_revision = "0006"


def upgrade():
    for model in (CustomerIdentification, ItemAppraisal, PrintTemplate):
        model.__table__.create(op.get_bind())
    op.execute("CREATE UNIQUE INDEX uq_active_print_template ON print_templates(branch_id,kind) WHERE status='ACTIVE'")


def downgrade():
    for model in (PrintTemplate, ItemAppraisal, CustomerIdentification):
        model.__table__.drop(op.get_bind())
