from fastapi import APIRouter

from app.api.v1 import admin, auth, contracts, customers, items, operations, reports

api_router = APIRouter()
for module in (auth, admin, customers, items, contracts, operations, reports):
    api_router.include_router(module.router)
