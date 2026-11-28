"""Idempotency keys (BR-PAY-005, FR-PAY-007, NFR-CON-002).

Usage in a router:
    replay = idem.begin(db, actor, key, endpoint, body)
    if replay: return replay
    result = service(...)
    return idem.finish(db, actor, key, 201, result)

The key row is inserted in the same transaction as the posting; a concurrent duplicate blocks on the unique key
and then sees the committed response (replay) or receives REQUEST_IN_PROGRESS.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.context import Actor
from app.core.errors import ApiError
from app.models.system import IdempotencyKey


def _hash(body) -> str:
    return hashlib.sha256(json.dumps(jsonable_encoder(body), sort_keys=True, default=str).encode()).hexdigest()


def begin(db: Session, actor: Actor, key: str, endpoint: str, body) -> JSONResponse | None:
    h = _hash(body)
    now = datetime.now(timezone.utc)
    res = db.execute(insert(IdempotencyKey).values(user_id=actor.user_id, key=key, endpoint=endpoint, request_hash=h,
                                                   status="IN_PROGRESS", expires_at=now + timedelta(hours=24))
                     .on_conflict_do_nothing(index_elements=["user_id", "key"]).returning(IdempotencyKey.key))
    if res.first() is not None:
        return None
    row = db.execute(select(IdempotencyKey).where(IdempotencyKey.user_id == actor.user_id, IdempotencyKey.key == key)
                     .with_for_update(nowait=False)).scalar_one()
    if row.endpoint != endpoint or row.request_hash != h:
        raise ApiError(422, "IDEMPOTENCY_KEY_REUSED", "This Idempotency-Key was already used for a different request")
    if row.status != "DONE":
        raise ApiError(409, "REQUEST_IN_PROGRESS", "An identical request is still being processed")
    return JSONResponse(row.response_body, status_code=row.response_status or 200,
                        headers={"Idempotent-Replay": "true"})


def finish(db: Session, actor: Actor, key: str, status: int, body) -> JSONResponse:
    payload = jsonable_encoder(body)
    row = db.execute(select(IdempotencyKey).where(IdempotencyKey.user_id == actor.user_id,
                                                  IdempotencyKey.key == key)).scalar_one()
    row.status, row.response_status, row.response_body = "DONE", status, payload
    return JSONResponse(payload, status_code=status)
