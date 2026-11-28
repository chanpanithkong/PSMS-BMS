"""Append-only audit writer (FR-CFG-012, BR-AUD-001). Called inside the business transaction."""
import json
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.context import Actor
from app.models.auth import AuditLog

SENSITIVE_KEYS = {"password", "password_hash", "token", "token_hash", "csrf_token", "id_number", "id_number_enc",
                  "id_number_hash", "secret", "new_password", "current_password"}


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("***" if k in SENSITIVE_KEYS else _clean(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, (Decimal, uuid.UUID)):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, bytes):
        return "<binary>"
    return value


def snapshot(obj, fields: list[str] | None = None) -> dict:
    cols = fields or [c.key for c in obj.__table__.columns]
    return _clean({c: getattr(obj, c) for c in cols})


def audit(db: Session, actor: Actor, action: str, *, entity_type: str | None = None, entity_id: Any = None,
          before: dict | None = None, after: dict | None = None, reason: str | None = None,
          approval_request_id: uuid.UUID | None = None, contract_id: uuid.UUID | None = None,
          outcome: str = "SUCCESS", amount: Decimal | None = None, branch_id: uuid.UUID | None = None) -> None:
    db.add(AuditLog(
        business_date=actor.business_date, branch_id=branch_id or actor.branch_id, user_id=actor.user_id,
        username=actor.username, roles=actor.roles, action=action, entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None, contract_id=contract_id,
        before=_clean(before) if before else None, after=_clean(after) if after else None, reason=reason,
        approval_request_id=approval_request_id, request_id=actor.request_id, ip=actor.ip,
        user_agent=actor.user_agent, outcome=outcome, amount=amount,
    ))


def to_json(value: Any) -> Any:
    return json.loads(json.dumps(_clean(value)))
