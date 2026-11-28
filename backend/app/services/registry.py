"""Import domain services so that they register their approval executors."""
from app.services import (amendments, cash, collections, contracts, forfeiture, items, payments, products, redemption,  # noqa: F401
                          renewals, settings)
