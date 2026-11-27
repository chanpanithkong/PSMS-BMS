from alembic import op
from models import PaymentPosting, Reversal, Refund

revision = "0003"
down_revision = "0002"


def upgrade():
    for model in (PaymentPosting, Reversal, Refund):
        model.__table__.create(op.get_bind())


def downgrade():
    for model in (Refund, Reversal, PaymentPosting):
        model.__table__.drop(op.get_bind())
