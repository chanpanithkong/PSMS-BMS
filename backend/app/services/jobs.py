"""Outbox / background jobs (NFR-REL-001): documents and notifications never roll back postings."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.system import Job


def enqueue(db: Session, type_: str, payload: dict, dedupe_key: str | None = None) -> None:
    stmt = insert(Job).values(id=uuid.uuid4(), type=type_, payload=payload, dedupe_key=dedupe_key, status="PENDING")
    if dedupe_key:
        stmt = stmt.on_conflict_do_nothing(index_elements=["dedupe_key"])
    db.execute(stmt)


def claim(db: Session, limit: int = 10) -> list[Job]:
    jobs = db.execute(select(Job).where(Job.status == "PENDING", Job.run_after <= datetime.now(timezone.utc))
                      .order_by(Job.created_at).limit(limit).with_for_update(skip_locked=True)).scalars().all()
    for j in jobs:
        j.status, j.locked_at, j.attempts = "RUNNING", datetime.now(timezone.utc), j.attempts + 1
    return list(jobs)
