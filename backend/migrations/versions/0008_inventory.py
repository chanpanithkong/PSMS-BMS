from alembic import op
from models import InventoryCount, InventoryCountLine

revision = "0008"
down_revision = "0007"


def upgrade():
    InventoryCount.__table__.create(op.get_bind())
    InventoryCountLine.__table__.create(op.get_bind())
    op.execute("CREATE UNIQUE INDEX uq_open_inventory_location ON inventory_counts(branch_id,location) WHERE status='OPEN'")


def downgrade():
    InventoryCountLine.__table__.drop(op.get_bind())
    InventoryCount.__table__.drop(op.get_bind())
