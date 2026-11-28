"""Background report exports (FR-RPT-007): queued, generated as the requesting user, notified, expiring."""
from sqlalchemy import text

BODY = {"filters": {"date_from": "2020-01-01", "date_to": "2100-01-01"}, "format": "xlsx", "sort": "action"}


def _work():
    from app.worker import process_jobs
    return process_jobs()


def _mine(user):
    return user.get("/reports/exports/mine").json()


def test_export_runs_in_background_and_notifies(users):
    aud = users["auditor"]
    r = aud.post("/reports/RPT-13/exports", BODY)
    assert r.status_code == 202 and r.json()["status"] == "QUEUED", r.text
    jid = r.json()["id"]
    assert aud.get(f"/reports/exports/{jid}/download").status_code == 409            # not ready yet
    assert _work() >= 1
    ready = next(e for e in _mine(aud) if e["id"] == jid)
    assert ready["status"] == "READY" and ready["rows"] > 0 and ready["expires_at"], ready
    d = aud.get(f"/reports/exports/{jid}/download")
    assert d.status_code == 200 and d.content[:2] == b"PK", d.text[:200]               # xlsx (zip)
    assert "attachment" in d.headers["content-disposition"]
    notes = aud.get("/notifications", params={"status": "all"}).json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any(n["type"] == "REPORT_READY" for n in items), items
    assert users["owner"].get(f"/reports/exports/{jid}/download").status_code == 404   # only the requester
    assert jid not in [e["id"] for e in _mine(users["owner"])]
    log = aud.get("/audit-logs", params={"action": "report.export"}).json()["items"]
    assert {"report.export_requested", "report.export", "report.export_download"} <= {e["action"] for e in log}


def test_permissions_are_checked_when_asked_and_when_run(users):
    assert users["cashier"].post("/reports/RPT-13/exports", BODY).status_code == 403
    jid = users["auditor"].post("/reports/RPT-13/exports", BODY).json()["id"]
    uid = next(u["id"] for u in users["admin"].get("/users").json()["items"] if u["username"] == "auditor")
    assert users["admin"].post(f"/users/{uid}/status", {"status": "INACTIVE", "reason": "left the company"}).status_code == 200
    _work()
    from app.core.db import engine
    with engine.connect() as conn:
        status = conn.execute(text("SELECT status FROM jobs WHERE id = :id"), {"id": jid}).scalar()
    assert status == "FAILED"                                                          # never generated for a deactivated user


def test_expired_exports_are_refused_and_deleted(users):
    from app.core.db import SessionLocal, engine
    from app.core.storage import storage
    from app.models.customers import StoredFile
    from app.reports import background
    aud = users["auditor"]
    jid = aud.post("/reports/RPT-13/exports", BODY).json()["id"]
    _work()
    with engine.begin() as conn:
        conn.execute(text("UPDATE jobs SET result = jsonb_set(result, '{expires_at}', '\"2000-01-01T00:00:00+00:00\"') WHERE id = :id"),
                     {"id": jid})
        file_id = conn.execute(text("SELECT result->>'file_id' FROM jobs WHERE id = :id"), {"id": jid}).scalar()
    assert aud.get(f"/reports/exports/{jid}/download").status_code == 410
    assert next(e for e in _mine(aud) if e["id"] == jid)["status"] == "EXPIRED"
    with SessionLocal() as db:
        key = db.get(StoredFile, file_id).storage_key
        assert storage().exists(key)
        assert background.purge_expired(db) == 1
        db.commit()
        assert not storage().exists(key) and background.purge_expired(db) == 0


def test_large_exports_are_sent_to_the_background(users, monkeypatch):
    from app.services import settings as settings_svc
    real = settings_svc.get
    monkeypatch.setattr(settings_svc, "get", lambda db, key, default=None: 1 if key == "report.sync_export_max_rows" else real(db, key, default))
    r = users["auditor"].post("/reports/RPT-13/runs", {"filters": BODY["filters"], "format": "xlsx"})
    assert r.status_code == 413 and r.json()["code"] == "EXPORT_TOO_LARGE" and r.json()["limit"] == 1, r.text
    assert users["auditor"].post("/reports/RPT-13/runs", {"filters": BODY["filters"], "format": "json"}).status_code == 200
