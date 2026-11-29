"""Own profile (display name, email): editable by the user, validated and audited; roles and username are not."""


def test_user_updates_own_name_and_email(users):
    c = users["cashier"]
    r = c.patch("/auth/me", {"display_name": "  Sok   Dara  ", "email": "Sok.Dara@Example.test"})
    assert r.status_code == 200, r.text
    assert r.json()["display_name"] == "Sok Dara" and r.json()["email"] == "sok.dara@example.test"
    bad = c.patch("/auth/me", {"email": "not-an-email"})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "email"
    assert c.patch("/auth/me", {"roles": ["OWNER"]}).status_code == 422                 # unknown fields refused
    assert c.patch("/auth/me", {"email": ""}).json()["email"] is None                    # email can be cleared
    logs = users["owner"].get("/audit-logs", params={"action": "user.profile_update"}).json()["items"]
    assert logs and logs[0]["username"] == "cashier"
