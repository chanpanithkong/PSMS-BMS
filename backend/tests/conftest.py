"""Integration test fixtures. Requires a disposable PostgreSQL database:

    TEST_DATABASE_URL=postgresql+psycopg://psms:psms_test_pw@127.0.0.1:55432/psms_test

The schema is recreated by Alembic once per session; each test runs on a truncated, re-seeded database.
"""
import os
import uuid

import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://psms:psms_test_pw@127.0.0.1:55432/psms_test")
os.environ["DATABASE_URL"] = TEST_DB
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("INITIAL_ADMIN_PASSWORD", "Admin-Test-Pass-2027")
os.environ.setdefault("FILE_STORAGE_PATH", os.path.join(os.path.dirname(__file__), ".files"))
os.environ.setdefault("LOGIN_RATE_PER_MINUTE", "1000")
os.environ.setdefault("API_RATE_PER_MINUTE", "0")      # the general limit is tested on its own

ADMIN_PW = os.environ["INITIAL_ADMIN_PASSWORD"]
PW = "Correct-Horse-Battery-9"


def _db_available() -> bool:
    import psycopg
    try:
        base = TEST_DB.replace("postgresql+psycopg://", "postgresql://")
        admin_url = base.rsplit("/", 1)[0] + "/postgres"
        with psycopg.connect(admin_url, autocommit=True, connect_timeout=3) as conn:
            name = base.rsplit("/", 1)[1]
            if not conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
                conn.execute(f'CREATE DATABASE "{name}"')
        return True
    except Exception:
        return False


@pytest.fixture(scope="session")
def database():
    if not _db_available():
        pytest.skip("PostgreSQL test database not available")
    from alembic import command
    from alembic.config import Config
    here = os.path.dirname(__file__)
    cfg = Config(os.path.join(here, "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "..", "migrations"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture()
def db_clean(database):
    from sqlalchemy import text

    from app.core.db import SessionLocal, engine
    from app.seed import seed
    with engine.begin() as conn:
        tables = [r[0] for r in conn.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'"))]
        conn.execute(text("SET session_replication_role = replica"))   # bypass immutability triggers for cleanup
        conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " CASCADE"))
        conn.execute(text("SET session_replication_role = DEFAULT"))
    with SessionLocal() as s:
        seed(s)
        s.commit()
    from app.core import deps
    deps._tz_cache["tz"] = None
    yield


class Client:
    """Thin wrapper around TestClient that adds CSRF and idempotency headers."""

    def __init__(self, app):
        from fastapi.testclient import TestClient
        self.c = TestClient(app)

    def _headers(self, method, idem, extra):
        h = dict(extra or {})
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            csrf = self.c.cookies.get("psms_csrf")
            if csrf:
                h["X-CSRF-Token"] = csrf
        if idem:
            h["Idempotency-Key"] = idem if isinstance(idem, str) else str(uuid.uuid4())
        return h

    def get(self, url, **kw):
        return self.c.get("/api/v1" + url, **kw)

    def post(self, url, json=None, idem=None, headers=None, **kw):
        return self.c.post("/api/v1" + url, json=json, headers=self._headers("POST", idem, headers), **kw)

    def put(self, url, json=None, headers=None):
        return self.c.put("/api/v1" + url, json=json, headers=self._headers("PUT", None, headers))

    def patch(self, url, json=None, headers=None):
        return self.c.patch("/api/v1" + url, json=json, headers=self._headers("PATCH", None, headers))

    def login(self, username, password):
        r = self.post("/auth/login", {"username": username, "password": password})
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture()
def app(db_clean):
    from app.main import app as fastapi_app
    return fastapi_app


@pytest.fixture()
def new_client(app):
    return lambda: Client(app)


@pytest.fixture()
def admin(new_client):
    c = new_client()
    c.login("sysadmin", ADMIN_PW)
    r = c.post("/auth/password/change", {"current_password": ADMIN_PW, "new_password": PW})
    assert r.status_code == 204, r.text
    return c


ROLE_USERS = [("owner", ["OWNER"]), ("owner2", ["OWNER"]), ("manager", ["MANAGER"]), ("manager2", ["MANAGER"]),
              ("officer", ["LOAN_OFFICER"]), ("cashier", ["CASHIER"]), ("cashier2", ["CASHIER"]),
              ("custodian", ["CUSTODIAN"]), ("accountant", ["ACCOUNTANT"]), ("auditor", ["AUDITOR"])]


@pytest.fixture()
def users(admin, new_client):
    """One user per role (plus a second owner, manager and cashier) as logged-in clients."""
    clients = {}
    for username, roles in ROLE_USERS:
        r = admin.post("/users", {"username": username, "display_name": username.title(), "roles": roles,
                                  "temporary_password": "Temp-Password-123!", "reason": "test fixture"})
        assert r.status_code == 201, r.text
        c = new_client()
        c.login(username, "Temp-Password-123!")
        r = c.post("/auth/password/change", {"current_password": "Temp-Password-123!", "new_password": PW})
        assert r.status_code == 204, r.text
        clients[username] = c
    clients["admin"] = admin
    return clients


@pytest.fixture(autouse=True)
def ledger_integrity(request):
    """After every test that touched the database, the integrity check (NFR-INT-004, FR-PAY-012) must be clean: every
    workflow leaves allocations, balances and cached contract fields consistent with the ledger. Tests that corrupt
    data on purpose opt out with @pytest.mark.integrity_differences_expected."""
    yield
    if "db_clean" not in request.fixturenames or request.node.get_closest_marker("integrity_differences_expected"):
        return
    rep = getattr(request.node, "rep_call", None)
    if rep is not None and rep.failed:
        return
    from sqlalchemy import select
    from app.core.db import SessionLocal
    from app.models.auth import Branch
    from app.services import collections
    with SessionLocal() as db:
        diffs = [d for b in db.execute(select(Branch.id)).scalars() for d in collections.integrity_check(db, b)["differences"]]
    assert not diffs, f"ledger integrity differences after test: {diffs}"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    if call.when == "call":
        item.rep_call = outcome.get_result()



def pytest_configure(config):
    config.addinivalue_line("markers", "integrity_differences_expected: the test corrupts data on purpose")
