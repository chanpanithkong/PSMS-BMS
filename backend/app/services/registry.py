"""Import domain services so that they register their approval executors."""
from app.services import (amendments, cash, collections, contracts, expenses, forfeiture, items, payments, products,  # noqa: F401
                          redemption, renewals, retention, settings)
