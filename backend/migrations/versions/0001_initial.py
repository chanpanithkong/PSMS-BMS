from alembic import op
from database import Base
import models

revision = "0001"
down_revision = None

TABLES = [models.User, models.LoginSession, models.Customer, models.Item, models.Product,
          models.Contract, models.Charge, models.CashSession, models.Movement, models.Payment,
          models.Allocation, models.Audit]

def upgrade():
    Base.metadata.create_all(op.get_bind(), tables=[model.__table__ for model in TABLES])

def downgrade():
    Base.metadata.drop_all(op.get_bind(), tables=[model.__table__ for model in TABLES])
