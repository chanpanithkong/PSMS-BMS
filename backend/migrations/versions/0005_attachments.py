from alembic import op
from models import Attachment

revision = "0005"
down_revision = "0004"


def upgrade():
    Attachment.__table__.create(op.get_bind())


def downgrade():
    Attachment.__table__.drop(op.get_bind())
