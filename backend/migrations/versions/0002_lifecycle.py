from alembic import op
from models import Renewal, Approval, LifecyclePolicy, Notice, Disposal

revision = "0002"
down_revision = "0001"

def upgrade():
    for model in (Renewal, Approval, LifecyclePolicy, Notice, Disposal):
        model.__table__.create(op.get_bind(), checkfirst=True)

def downgrade():
    for model in (Disposal, Notice, LifecyclePolicy, Approval, Renewal):
        model.__table__.drop(op.get_bind(), checkfirst=True)
