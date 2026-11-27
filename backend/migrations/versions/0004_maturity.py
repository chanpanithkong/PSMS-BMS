from alembic import op
from models import MaturityEvaluation

revision = "0004"
down_revision = "0003"

def upgrade():
    MaturityEvaluation.__table__.create(op.get_bind())

def downgrade():
    MaturityEvaluation.__table__.drop(op.get_bind())
