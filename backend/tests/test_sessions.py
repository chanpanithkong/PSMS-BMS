"""Session security (FR-AUTH-007): users and administrators can see and end sessions; ended sessions stop working."""
from tests.conftest import PW


def _second_login(new_client, username):
    c = new_client()
    c.login(username, PW)
    return c


def test_user_sees_own_sessions_and_ends_another_device(users, new_client):
    phone = _second_login(new_client, "cashier")
    mine = users["cashier"].get("/auth/sessions").json()
    assert len(mine) == 2 and sum(s["is_current"] for s in mine) == 1
    other = next(s for s in mine if not s["is_current"])
    current = next(s for s in mine if s["is_current"])
    assert users["cashier"].post(f"/auth/sessions/{current['id']}/revoke", {"reason": "oops"}).status_code == 422
    r = users["cashier"].post(f"/auth/sessions/{other['id']}/revoke", {"reason": "Left signed in at the counter"})
    assert r.status_code == 204, r.text
    assert phone.get("/auth/me").status_code == 401                    # ended immediately
    assert users["cashier"].get("/auth/me").status_code == 200
    assert len(users["cashier"].get("/auth/sessions").json()) == 1


def test_users_cannot_touch_other_users_sessions(users):
    officer_session = users["officer"].get("/auth/sessions").json()[0]["id"]
    assert users["cashier"].post(f"/auth/sessions/{officer_session}/revoke", {"reason": "x" * 5}).status_code == 404
    assert users["cashier"].get("/sessions").status_code == 403
    assert users["owner"].post(f"/sessions/{officer_session}/revoke", {"reason": "x" * 5}).status_code == 403
    assert users["officer"].get("/auth/me").status_code == 200


def test_administrator_lists_and_revokes_sessions(users, new_client):
    admin = users["admin"]
    laptop = _second_login(new_client, "officer")
    live = admin.get("/sessions").json()
    officer = [s for s in live if s["user"]["username"] == "officer"]
    assert len(officer) == 2 and {s["user"]["name"] for s in officer} == {"Officer"}
    assert any(s["is_current"] and s["user"]["username"] == "sysadmin" for s in live)
    assert admin.post(f"/sessions/{officer[0]['id']}/revoke", {"reason": ""}).status_code == 422     # reason required
    assert admin.post(f"/sessions/{officer[0]['id']}/revoke", {"reason": "Shared computer"}).status_code == 204
    assert admin.post(f"/sessions/{officer[0]['id']}/revoke", {"reason": "again"}).status_code == 409
    uid = officer[0]["user"]["id"]
    r = admin.post(f"/users/{uid}/sessions/revoke", {"reason": "Lost phone"})
    assert r.status_code == 200 and r.json()["revoked"] == 1, r.text
    assert users["officer"].get("/auth/me").status_code == 401 and laptop.get("/auth/me").status_code == 401
    assert not [s for s in admin.get("/sessions").json() if s["user"]["username"] == "officer"]
    log = users["auditor"].get("/audit-logs", params={"action": "auth.session_revoke"}).json()["items"]
    assert {e["action"] for e in log} == {"auth.session_revoke", "auth.session_revoke_all"}
