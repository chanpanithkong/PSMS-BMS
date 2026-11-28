"""Interface language preference (FR-DOC-010): saved per user, validated, audited."""


def test_language_preference_is_saved_and_validated(users, new_client):
    from tests.conftest import PW
    c = users["cashier"]
    assert c.get("/auth/me").json()["preferred_language"] == "en"
    r = c.put("/auth/me/language", {"language": "km"})
    assert r.status_code == 200 and r.json()["preferred_language"] == "km", r.text
    assert c.put("/auth/me/language", {"language": "fr"}).status_code == 422
    other = new_client()                                           # follows the user to another device
    other.login("cashier", PW)
    assert other.get("/auth/me").json()["preferred_language"] == "km"
    log = users["auditor"].get("/audit-logs", params={"action": "user.language"}).json()["items"]
    assert len(log) == 1 and log[0]["after"] == {"language": "km"}
