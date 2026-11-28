"""Authentication, sessions, RBAC and approval-rule tests (FR-AUTH-*, BR-AUT-*)."""
from tests.conftest import ADMIN_PW, PW


def test_login_generic_error(new_client):
    c = new_client()
    r1 = c.post("/auth/login", {"username": "nobody", "password": "x"})
    r2 = c.post("/auth/login", {"username": "sysadmin", "password": "wrong"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["detail"] == r2.json()["detail"]          # FR-AUTH-001 AC2
    assert r1.headers["content-type"].startswith("application/problem+json")
    assert r1.json()["request_id"]


def test_temporary_password_must_be_changed(new_client):
    c = new_client()
    me = c.login("sysadmin", ADMIN_PW)
    assert me["must_change_password"] is True
    assert c.get("/users").json()["code"] == "PASSWORD_CHANGE_REQUIRED"
    assert c.post("/auth/password/change", {"current_password": ADMIN_PW, "new_password": "short"}).status_code == 422
    assert c.post("/auth/password/change", {"current_password": ADMIN_PW, "new_password": "password123"}).status_code == 422
    assert c.post("/auth/password/change", {"current_password": ADMIN_PW, "new_password": PW}).status_code == 204
    assert c.get("/users").status_code == 200


def test_lockout_after_five_failures(admin, new_client):
    admin.post("/users", {"username": "victim", "display_name": "V", "roles": ["CASHIER"],
                          "temporary_password": "Temp-Password-123!", "reason": "test"})
    c = new_client()
    for _ in range(5):
        assert c.post("/auth/login", {"username": "victim", "password": "bad"}).status_code == 401
    r = c.post("/auth/login", {"username": "victim", "password": "Temp-Password-123!"})
    assert r.json()["code"] == "ACCOUNT_LOCKED"                # FR-AUTH-008 AC1
    assert admin.get("/audit-logs?action=auth.lockout").json()["total"] == 1


def test_logout_revokes_session(admin):
    token = admin.c.cookies.get("psms_session")
    assert admin.post("/auth/logout").status_code == 204
    admin.c.cookies.set("psms_session", token)
    assert admin.get("/auth/me").status_code == 401             # FR-AUTH-002 AC1


def test_csrf_required(admin):
    r = admin.c.post("/api/v1/users", json={})
    assert r.status_code == 403 and r.json()["code"] == "CSRF_FAILED"


def test_unknown_fields_rejected(admin):
    r = admin.post("/users", {"username": "abc", "display_name": "A", "roles": ["CASHIER"],
                              "temporary_password": "Temp-Password-123!", "is_admin": True})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


def test_role_matrix_enforced(users):
    assert users["cashier"].get("/users").status_code == 403
    assert users["auditor"].get("/users").status_code == 200
    assert users["auditor"].post("/users", {"username": "zz", "display_name": "Z", "roles": ["CASHIER"],
                                            "temporary_password": "Temp-Password-123!"}).status_code == 403
    me = users["admin"].get("/auth/me").json()
    # SYSADMIN has no financial or customer permissions (SRS §1.6)
    assert not {"payment.record", "loan.disburse", "customer.view", "contract.approve"} & set(me["permissions"])


def test_cannot_change_own_roles_or_status(users):
    admin = users["admin"]
    me = admin.get("/auth/me").json()
    assert admin.patch(f"/users/{me['id']}", {"roles": ["OWNER"], "reason": "escalate"}).status_code == 403
    assert admin.post(f"/users/{me['id']}/status", {"status": "INACTIVE", "reason": "test"}).status_code == 403


def test_deactivation_revokes_sessions(users):
    cashier = next(u for u in users["admin"].get("/users?q=cashier").json()["items"] if u["username"] == "cashier")
    assert users["cashier"].get("/auth/me").status_code == 200
    assert users["admin"].post(f"/users/{cashier['id']}/status", {"status": "INACTIVE", "reason": "left"}).status_code == 200
    assert users["cashier"].get("/auth/me").status_code == 401   # FR-AUTH-003 AC2


def test_policy_change_requires_owner_approval(users):
    r = users["manager"].put("/settings/approval.loan_threshold", {"value": {"USD": "1000.00"}, "reason": "proposal"})
    assert r.status_code == 200 and r.json()["status"] == "PENDING_APPROVAL"
    req_id = r.json()["approval_request_id"]
    assert users["manager2"].post(f"/approval-requests/{req_id}/decision", {"decision": "APPROVE"}).status_code == 403
    r = users["owner"].post(f"/approval-requests/{req_id}/decision", {"decision": "APPROVE", "note": "ok"})
    assert r.status_code == 200 and r.json()["status"] == "EXECUTED"
    s = {x["key"]: x for x in users["owner"].get("/settings").json()}
    assert s["approval.loan_threshold"]["value"] == {"USD": "1000.00"}
    assert s["approval.loan_threshold"]["business_approved"] is True


def test_self_approval_blocked(users):
    r = users["owner"].put("/settings/cash.difference_tolerance", {"value": {"USD": "1.00"}, "reason": "proposal"})
    req_id = r.json()["approval_request_id"]
    r = users["owner"].post(f"/approval-requests/{req_id}/decision", {"decision": "APPROVE"})
    assert r.status_code == 403 and r.json()["code"] == "SELF_APPROVAL_NOT_ALLOWED"
    assert users["owner2"].post(f"/approval-requests/{req_id}/decision", {"decision": "REJECT"}).status_code == 422
    r = users["owner2"].post(f"/approval-requests/{req_id}/decision", {"decision": "REJECT", "note": "no"})
    assert r.json()["status"] == "REJECTED"


def test_technical_setting_by_sysadmin_only(users):
    assert users["admin"].put("/settings/business.timezone", {"value": "Asia/Bangkok", "reason": "move"}).status_code == 200
    assert users["owner"].put("/settings/business.timezone", {"value": "Asia/Bangkok", "reason": "try change"}).status_code == 403
    assert users["admin"].put("/settings/business.timezone", {"value": "Mars/Base", "reason": "bad zone"}).status_code == 422


def test_every_route_has_permission_mapping(app):
    """FR-AUTH-005 AC1: fails if any non-public endpoint lacks a permission mapping."""
    from fastapi.routing import APIRoute

    def tagged(dependant):
        return any(getattr(d.call, "_psms_auth", None) or tagged(d) for d in dependant.dependencies)

    missing = [f"{sorted(r.methods)} {r.path}" for r in app.routes
               if isinstance(r, APIRoute) and r.path.startswith("/api/v1") and not tagged(r.dependant)]
    assert missing == []


def test_numbering_pattern_setting(users):
    r = users["admin"].put("/settings/numbering.patterns", {"value": {"customer": "C{BR}-{SEQ:4}"}, "reason": "shorter numbers"})
    assert r.status_code == 200
    users["manager"].put("/settings/customer.accepted_id_types", {"value": ["NATIONAL_ID"], "reason": "setup"})
    c = users["officer"].post("/customers", {"full_name_en": "Pattern Test", "contacts": [{"value": "012000111", "is_primary": True}]})
    assert c.status_code == 201 and c.json()["customer_number"] == "C01-0001"


def test_login_rate_limit_per_user(new_client, monkeypatch):
    from app.core.config import get_settings
    from app.services import auth
    monkeypatch.setattr(get_settings(), "login_rate_per_minute", 3)
    auth._attempts.clear()
    c = new_client()
    codes = [c.post("/auth/login", {"username": "someone", "password": "x"}).status_code for _ in range(4)]
    assert codes[-1] == 429 and codes[0] == 401
    assert c.post("/auth/login", {"username": "other", "password": "x"}).status_code == 401   # other users unaffected
    auth._attempts.clear()
