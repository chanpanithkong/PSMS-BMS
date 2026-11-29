"""Background worker: outbox jobs (documents) and daily maturity/overdue evaluation (FR-MAT-002, NFR-REL-001/003/004).

Run: python -m app.worker
"""
import logging
import signal
import time
import traceback
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.context import Actor
from app.core.db import SessionLocal
from app.main import configure_logging
from app.models.auth import Branch
from app.models.system import Job
from app.services import jobs as jobs_svc
from app.services import registry  # noqa: F401
from app.services import settings as settings_svc

log = logging.getLogger("psms.worker")
_stop = False


def _stop_handler(*_):
    global _stop
    _stop = True


def system_actor(db, user_id=None) -> Actor:
    branch = db.execute(select(Branch).limit(1)).scalar_one()
    return Actor(user_id=uuid.UUID(user_id) if user_id else None, username="system", branch_id=branch.id, roles=["SYSTEM"],
                 business_date=settings_svc.business_date(db), branch_ids=[branch.id])


def process_jobs(max_jobs: int = 20) -> int:
    from app.documents.service import BUILDERS
    done = 0
    with SessionLocal() as db:
        claimed = jobs_svc.claim(db, max_jobs)
        db.commit()
        ids = [j.id for j in claimed]
    for jid in ids:
        with SessionLocal() as db:
            job = db.get(Job, jid)
            try:
                if job.type == "REPORT_EXPORT":
                    from app.reports import background
                    job.result = background.run_export(db, job)
                else:
                    actor = system_actor(db, job.payload.get("user_id"))
                    fn = BUILDERS.get(job.type)
                    if fn is None:
                        raise RuntimeError(f"Unknown job type {job.type}")
                    fn(db, actor, job.payload)
                job.status, job.finished_at, job.error = "DONE", datetime.now(timezone.utc), None
                db.commit()
                done += 1
            except Exception as exc:  # noqa: BLE001 - job isolation: never affects postings
                db.rollback()
                job = db.get(Job, jid)
                job.error = f"{exc}\n{traceback.format_exc()[-1500:]}"
                permanent = getattr(exc, "status", 500) in (403, 404, 422)      # e.g. permission withdrawn
                if job.attempts >= 5 or permanent:
                    job.status = "FAILED"
                    if job.type == "REPORT_EXPORT":
                        from app.services import notifications as n
                        u = job.payload.get("user_id")
                        n.notify(db, system_actor(db).branch_id, [uuid.UUID(u)], "REPORT_FAILED",
                                 f"{job.payload.get('code')} export failed", str(exc)[:300], severity="WARNING",
                                 dedupe_key=f"rptfail:{job.id}")
                    from app.services import notifications
                    notifications.notify_permission(db, system_actor(db).branch_id, "system.jobs.run", "JOB_FAILED",
                                                    f"Background job failed: {job.type}", str(exc)[:300],
                                                    severity="CRITICAL", dedupe_key=f"jobfail:{job.id}")
                else:
                    job.status, job.run_after = "PENDING", datetime.now(timezone.utc) + timedelta(seconds=30 * job.attempts)
                db.commit()
                log.warning("job failed", extra={"job_type": job.type, "error": str(exc)[:500]})
    return done


def send_messages() -> int:
    """Outgoing email/SMS (FR-DOC-009): sent outside the posting transaction; retried with back-off."""
    from app.services import messaging
    with SessionLocal() as db:
        n = messaging.deliver_pending(db)
        db.commit()
        return n


def purge_exports() -> None:
    from app.reports import background
    with SessionLocal() as db:
        if background.purge_expired(db):
            db.commit()


def daily_evaluation() -> None:
    """Runs once per business date per branch; re-runs after missed days (idempotent)."""
    from app.services import collections
    with SessionLocal() as db:
        for b in db.execute(select(Branch)).scalars():
            actor = system_actor(db)
            actor.branch_id, actor.branch_ids = b.id, [b.id]
            result = collections.daily_evaluation(db, actor, b.id, actor.business_date, "SCHEDULE")
            db.commit()
            if result["status"] == "evaluated":
                log.info("daily evaluation completed")


def main():
    configure_logging()
    signal.signal(signal.SIGTERM, _stop_handler)
    signal.signal(signal.SIGINT, _stop_handler)
    last_eval = 0.0
    log.info("worker started")
    while not _stop:
        try:
            process_jobs()
            send_messages()
            if time.monotonic() - last_eval > 300:
                daily_evaluation()
                purge_exports()
                last_eval = time.monotonic()
        except Exception:  # noqa: BLE001
            log.exception("worker loop error")
        time.sleep(3)


if __name__ == "__main__":
    main()
