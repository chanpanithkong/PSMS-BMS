"""Business settings (FR-CFG-007): branch profile and business-date cut-off."""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from app.services.settings import business_date_at

PP = ZoneInfo("Asia/Phnom_Penh")          # UTC+7


def test_cut_off_moves_late_postings_to_the_next_business_date():
    at = lambda h, m: datetime(2027, 3, 31, h - 7, m, tzinfo=timezone.utc)   # noqa: E731  local h:m in Phnom Penh
    assert business_date_at(at(17, 59), PP, "18:00") == date(2027, 3, 31)
    assert business_date_at(at(18, 0), PP, "18:00") == date(2027, 4, 1)      # at the cut-off: next day (month end)
    assert business_date_at(at(23, 30), PP, None) == date(2027, 3, 31)       # no cut-off: calendar date
    assert business_date_at(datetime(2027, 3, 31, 18, 0, tzinfo=timezone.utc), PP, None) == date(2027, 4, 1)  # local 01:00


def test_cut_off_setting_is_validated_and_applied(users):
    a = users["admin"]
    for bad in ("6pm", "25:00", "09:00", 18, "18:00:00"):
        r = a.put("/settings/business.date_cutoff", {"value": bad, "reason": "test"})
        assert r.status_code == 422, (bad, r.text)
    assert a.put("/settings/business.date_cutoff", {"value": "12:00", "reason": "close at noon"}).status_code == 200
    expected = business_date_at(datetime.now(timezone.utc), PP, "12:00")
    assert users["cashier"].get("/settings/public/runtime").json()["business_date"] == expected.isoformat()
    assert users["cashier"].get("/auth/me").json()["business_date"] == expected.isoformat()


def test_branch_profile_edit_is_audited_and_restricted(users):
    p = users["manager"].get("/branch-profile")
    assert p.status_code == 200 and p.json()["can_edit"] is False, p.text
    body = {"name_en": "Golden Pawn — Main Branch", "name_km": "ហាងបញ្ចាំមាស", "address": "No. 12, Street 51, Phnom Penh",
            "phone": "+855 23 123 456", "reason": "Registered trading name"}
    assert users["manager"].put("/branch-profile", body).status_code == 403
    assert users["owner"].put("/branch-profile", {**body, "phone": "call me"}).status_code == 422
    assert users["owner"].put("/branch-profile", {**body, "reason": ""}).status_code == 422
    r = users["owner"].put("/branch-profile", body)
    assert r.status_code == 200 and r.json()["name_km"] == "ហាងបញ្ចាំមាស", r.text
    assert users["owner"].put("/branch-profile", body).status_code == 422            # nothing changed
    assert users["admin"].put("/branch-profile", {**body, "phone": "+855 23 999 999", "reason": "new line"}).status_code == 200
    log = users["auditor"].get("/audit-logs", params={"action": "branch.profile_update"}).json()["items"]
    assert len(log) == 2 and log[-1]["after"]["name_en"] == "Golden Pawn — Main Branch" and log[-1]["before"]["name_en"] == "Main Branch"
