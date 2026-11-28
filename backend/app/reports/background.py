"""Background report exports (FR-RPT-007, NFR-PERF-004).

A user asks for an export; a REPORT_EXPORT job runs in the worker under that user's own permissions and branches
(re-checked at run time), stores the file privately, and notifies the user. Files expire after
`report.export_retention_hours`; expired files are deleted from storage and can no longer be downloaded.
"""
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.context import Actor
from app.core.errors import ApiError
from app.core.storage import storage
from app.models.auth import User
from app.models.customers import StoredFile
from app.models.system import Job
from app.services import jobs as jobs_svc
from app.services import notifications
from app.services import settings as settings_svc

JOB_TYPE = "REPORT_EXPORT"
MEDIA = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf"}


def request_export(db: Session, actor: Actor, code: str, filters: dict, fmt: str, sort: str | None, order: str) -> Job:
    from app.reports import catalogue
    if code not in catalogue.REPORTS:
        raise ApiError(404, "NOT_FOUND", "Unknown report")
    perm = catalogue.REPORTS[code][1]
    if not actor.can(perm):
        raise ApiError(403, "PERMISSION_DENIED", f"{code} requires {perm}")
    job_id = uuid.uuid4()
    jobs_svc.enqueue(db, JOB_TYPE, {"job_id": str(job_id), "user_id": str(actor.user_id), "code": code, "filters": filters,
                                    "format": fmt, "sort": sort, "order": order,
                                    "business_date": actor.business_date.isoformat() if actor.business_date else None},
                     dedupe_key=f"rpt:{job_id}")
    job = db.execute(select(Job).where(Job.dedupe_key == f"rpt:{job_id}")).scalar_one()
    audit(db, actor, "report.export_requested", entity_type="report", entity_id=code,
          after={"format": fmt, "filters": filters, "job": str(job.id)})
    return job


def _user_actor(db: Session, user_id: str, business_date: str | None) -> Actor:
    from datetime import date

    from app.core.deps import load_permissions
    u = db.get(User, uuid.UUID(user_id))
    if u is None or u.status != "ACTIVE":
        raise ApiError(403, "PERMISSION_DENIED", "The requesting user is no longer active")
    roles, perms, bands = load_permissions(db, u.id)
    return Actor(user_id=u.id, username=u.username, branch_id=u.branch_id, roles=roles, permissions=perms, bands=bands,
                 business_date=date.fromisoformat(business_date) if business_date else settings_svc.business_date(db),
                 branch_ids=[u.branch_id])


def run_export(db: Session, job: Job) -> dict:
    """Worker side: run the report as the requesting user and store the file."""
    from app.reports import catalogue, export
    from app.services import files as files_svc
    p = job.payload
    actor = _user_actor(db, p["user_id"], p.get("business_date"))
    rep = catalogue.sort_rows(catalogue.run(db, actor, p["code"], p["filters"]), p.get("sort"), p.get("order") or "asc")
    data = export.to_xlsx(rep) if p["format"] == "xlsx" else export.to_pdf(rep)
    f = files_svc.store_generated(db, actor, data, f"{p['code']}.{p['format']}", ctype=MEDIA[p["format"]], branch_id=actor.branch_id)
    hours = int(settings_svc.get(db, "report.export_retention_hours", 24))
    expires = datetime.now(timezone.utc) + timedelta(hours=hours)
    audit(db, actor, "report.export", entity_type="report", entity_id=p["code"],
          after={"format": p["format"], "filters": p["filters"], "rows": rep["row_count"], "background": True,
                 "job": str(job.id), "sha256": f.sha256})
    notifications.notify(db, actor.branch_id, [actor.user_id], "REPORT_READY", f"{p['code']} export is ready",
                         f"{rep['name']} · {rep['row_count']} rows · available until {expires:%Y-%m-%d %H:%M} UTC",
                         link="/reports?tab=exports", dedupe_key=f"rptready:{job.id}")
    return {"file_id": str(f.id), "rows": rep["row_count"], "name": rep["name"], "bytes": f.size_bytes,
            "expires_at": expires.isoformat()}


def _expired(job: Job) -> bool:
    exp = (job.result or {}).get("expires_at")
    return bool(exp) and datetime.fromisoformat(exp) <= datetime.now(timezone.utc)


def serialize(job: Job) -> dict:
    p, r = job.payload, job.result or {}
    status = "EXPIRED" if job.status == "DONE" and (_expired(job) or r.get("deleted")) else \
        {"PENDING": "QUEUED", "RUNNING": "RUNNING", "DONE": "READY", "FAILED": "FAILED"}.get(job.status, job.status)
    if job.status == "PENDING" and job.attempts:
        status = "RETRYING"
    return {"id": str(job.id), "code": p["code"], "format": p["format"], "filters": p["filters"], "status": status,
            "requested_at": job.created_at, "finished_at": job.finished_at, "rows": r.get("rows"), "name": r.get("name"),
            "bytes": r.get("bytes"), "expires_at": r.get("expires_at"),
            "error": (job.error or "").split("\n")[0][:300] if job.status in ("FAILED", "PENDING") and job.error else None}


def mine(db: Session, actor: Actor, limit: int = 50) -> list[Job]:
    return list(db.execute(select(Job).where(Job.type == JOB_TYPE, Job.payload["user_id"].astext == str(actor.user_id))
                           .order_by(Job.created_at.desc()).limit(limit)).scalars())


def download(db: Session, actor: Actor, job_id: uuid.UUID) -> tuple[bytes, str, str]:
    job = db.get(Job, job_id)
    if job is None or job.type != JOB_TYPE or job.payload.get("user_id") != str(actor.user_id):
        raise ApiError(404, "NOT_FOUND", "Export not found")
    if job.status != "DONE":
        raise ApiError(409, "INVALID_STATE", "The export is not ready yet")
    if _expired(job) or (job.result or {}).get("deleted"):
        raise ApiError(410, "EXPIRED", "This export has expired; run it again")
    f = db.get(StoredFile, uuid.UUID(job.result["file_id"]))
    audit(db, actor, "report.export_download", entity_type="report", entity_id=job.payload["code"], after={"job": str(job.id)})
    return storage().get(f.storage_key), MEDIA[job.payload["format"]], f"{job.payload['code']}.{job.payload['format']}"


def purge_expired(db: Session) -> int:
    """Delete the files of expired exports (FR-RPT-007 AC1); the job keeps its audit trail."""
    n = 0
    for job in db.execute(select(Job).where(Job.type == JOB_TYPE, Job.status == "DONE")).scalars():
        r = job.result or {}
        if r.get("deleted") or not _expired(job):
            continue
        f = db.get(StoredFile, uuid.UUID(r["file_id"]))
        if f is not None:
            storage().delete(f.storage_key)
        job.result = {**r, "deleted": True}
        n += 1
    return n
