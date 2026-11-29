"""Multi-factor authentication (FR-AUTH-010): TOTP second factor, mandatory per role, hashed single-use recovery codes."""
from sqlalchemy import text

from app.core import totp
from tests.conftest import PW


def _code(secret, ahead=0):
    return totp.code_at(secret.replace(" ", ""), totp.current_step() + ahead)


def _enrol(client):
    setup = client.post("/auth/mfa/setup")
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/PSMS:")
    assert (setup.json().get("qr_svg") or "").startswith("data:image/svg+xml")
    assert client.post("/auth/mfa/enable", {"code": "000000"}).status_code == 401
    r = client.post("/auth/mfa/enable", {"code": _code(secret)})
    assert r.status_code == 200, r.text
    return secret, r.json()["recovery_codes"]


def test_enrolled_user_needs_a_valid_code_and_codes_are_single_use(users, new_client):
    secret, recovery = _enrol(users["cashier"])
    assert len(recovery) == 10 and users["cashier"].get("/auth/mfa").json()["enabled"] is True
    c = new_client()
    first = c.post("/auth/login", {"username": "cashier", "password": PW})
    assert first.status_code == 200 and first.json()["mfa_required"] is True, first.text
    assert c.get("/auth/me").status_code == 401                                   # no session after the password alone
    ch = first.json()["challenge"]
    assert c.post("/auth/login/mfa", {"challenge": ch, "code": "123456"}).status_code == 401
    assert c.post("/auth/login/mfa", {"challenge": ch, "code": _code(secret)}).status_code == 401   # used at enrolment
    ok = c.post("/auth/login/mfa", {"challenge": ch, "code": _code(secret, 1)})
    assert ok.status_code == 200 and ok.json()["username"] == "cashier", ok.text
    assert c.get("/auth/me").status_code == 200
    assert c.post("/auth/login/mfa", {"challenge": ch, "code": _code(secret, 1)}).status_code == 401  # challenge spent
    # recovery code: works once
    d = new_client()
    ch2 = d.post("/auth/login", {"username": "cashier", "password": PW}).json()["challenge"]
    assert d.post("/auth/login/mfa", {"challenge": ch2, "recovery_code": recovery[0].lower()}).status_code == 200
    e = new_client()
    ch3 = e.post("/auth/login", {"username": "cashier", "password": PW}).json()["challenge"]
    assert e.post("/auth/login/mfa", {"challenge": ch3, "recovery_code": recovery[0]}).status_code == 401
    assert d.get("/auth/mfa").json()["recovery_codes_left"] == 9


def test_secrets_encrypted_and_recovery_codes_hashed(users):
    from app.core.db import engine
    secret, recovery = _enrol(users["officer"])
    with engine.connect() as conn:
        row = conn.execute(text("SELECT mfa_secret_enc, mfa_recovery_hashes::text FROM users WHERE username = 'officer'")).one()
    assert secret.replace(" ", "").encode() not in bytes(row[0])
    assert all(code not in row[1] and code.replace("-", "") not in row[1] for code in recovery)


def test_role_requiring_mfa_cannot_sign_in_without_enrolling(users, new_client):
    assert users["admin"].put("/settings/auth.mfa_required_roles", {"value": ["MANAGER"], "reason": "privileged"}).status_code == 200
    c = new_client()
    r = c.post("/auth/login", {"username": "manager", "password": PW})
    assert r.status_code == 200 and r.json()["mfa_enrolment_required"] is True, r.text
    assert c.get("/auth/me").status_code == 401
    secret = r.json()["setup"]["secret"]
    assert c.post("/auth/login/mfa", {"challenge": r.json()["challenge"]}).status_code == 422
    ok = c.post("/auth/login/mfa", {"challenge": r.json()["challenge"], "code": _code(secret)})
    assert ok.status_code == 200 and len(ok.json()["recovery_codes"]) == 10, ok.text
    status = c.get("/auth/mfa").json()
    assert status["enabled"] and status["required"]
    off = c.post("/auth/mfa/disable", {"password": PW, "code": _code(secret, 1)})
    assert off.status_code == 422 and off.json()["rule_id"] == "FR-AUTH-010", off.text
    # roles not listed are unaffected
    plain = new_client()
    assert "username" in plain.post("/auth/login", {"username": "cashier", "password": PW}).json()


def test_disable_needs_password_and_code_and_admin_can_reset(users, new_client):
    secret, _ = _enrol(users["accountant"])
    acc = users["accountant"]
    assert acc.post("/auth/mfa/disable", {"password": "wrong-password", "code": _code(secret, 1)}).status_code == 401
    assert acc.post("/auth/mfa/disable", {"password": PW, "code": _code(secret, 1)}).status_code == 204
    assert acc.get("/auth/mfa").json()["enabled"] is False
    secret, _ = _enrol(users["auditor"])
    uid = next(u["id"] for u in users["admin"].get("/users").json()["items"] if u["username"] == "auditor")
    assert users["admin"].post(f"/users/{uid}/mfa/reset", {"reason": "Lost phone"}).status_code == 200
    assert users["auditor"].get("/auth/me").status_code == 401                     # signed out everywhere
    c = new_client()
    assert "username" in c.post("/auth/login", {"username": "auditor", "password": PW}).json()   # password only again
    me = next(u["id"] for u in users["admin"].get("/users").json()["items"] if u["username"] == "sysadmin")
    assert users["admin"].post(f"/users/{me}/mfa/reset", {"reason": "self"}).status_code == 403


def test_repeated_bad_codes_lock_the_account(users, new_client):
    from app.core.config import get_settings
    secret, _ = _enrol(users["custodian"])
    c = new_client()
    for _ in range(get_settings().login_max_failures - 1):        # the wrong code tried at enrolment already counted
        ch = c.post("/auth/login", {"username": "custodian", "password": PW}).json()["challenge"]
        assert c.post("/auth/login/mfa", {"challenge": ch, "code": "000001"}).status_code == 401
    r = c.post("/auth/login", {"username": "custodian", "password": PW})
    assert r.status_code == 401 and r.json()["code"] == "ACCOUNT_LOCKED", r.text
