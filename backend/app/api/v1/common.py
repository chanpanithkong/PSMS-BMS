"""Shared API schema helpers."""
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Generic, TypeVar
from uuid import UUID

from fastapi import Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError

T = TypeVar("T")


class Strict(BaseModel):
    """Request bodies reject unknown fields (NFR-SEC-007)."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Reason(Strict):
    reason: str


class Page(BaseModel, Generic[T]):
    items: list[T]
    page: int
    page_size: int
    total: int


class PageParams:
    def __init__(self, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                 sort: str | None = Query(None, max_length=60)):
        self.page, self.page_size, self.sort = page, page_size, sort


def paginate(db: Session, stmt, params: PageParams, serialize, sortable: dict[str, Any] | None = None,
             default_order=None) -> dict:
    total = db.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar()
    if params.sort and sortable:
        orders = []
        for part in params.sort.split(","):
            desc = part.startswith("-")
            col = sortable.get(part.lstrip("-"))
            if col is None:
                raise ApiError(422, "VALIDATION_ERROR", f"Cannot sort by {part.lstrip('-')}")
            orders.append(col.desc() if desc else col.asc())
        stmt = stmt.order_by(*orders)
    elif default_order is not None:
        stmt = stmt.order_by(*default_order) if isinstance(default_order, (list, tuple)) else stmt.order_by(default_order)
    rows = db.execute(stmt.offset((params.page - 1) * params.page_size).limit(params.page_size)).all()
    items = [serialize(r[0] if len(r) == 1 else r) for r in rows]
    return {"items": items, "page": params.page, "page_size": params.page_size, "total": total}


def jsonable(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (UUID,)):
        return str(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    return v


def row(obj, fields: list[str], **extra) -> dict:
    d = {f: jsonable(getattr(obj, f)) for f in fields}
    d.update({k: jsonable(v) for k, v in extra.items()})
    return d
