"""General API rate limit (NFR-SEC-009): per session, or per IP when signed out; health checks exempt."""
import pytest

from app.core import ratelimit
from app.core.config import get_settings


@pytest.fixture()
def limit5(monkeypatch):
    ratelimit.reset()
    monkeypatch.setattr(get_settings(), "api_rate_per_minute", 5)
    yield
    ratelimit.reset()


def test_each_session_has_its_own_limit(users, limit5):
    c, other = users["cashier"], users["officer"]
    assert all(c.get("/auth/me").status_code == 200 for _ in range(5))
    r = c.get("/auth/me")
    assert r.status_code == 429 and r.json()["code"] == "RATE_LIMITED", r.text
    assert 1 <= int(r.headers["Retry-After"]) <= 61
    assert other.get("/auth/me").status_code == 200                      # other sessions unaffected
    assert c.c.get("/api/v1/health/live").status_code == 200             # health checks exempt


def test_signed_out_callers_are_limited_by_address(new_client, limit5):
    anon = new_client()
    codes = [anon.get("/auth/me").status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429, codes


def test_window_slides():
    ratelimit.reset()
    for t in range(3):
        assert ratelimit.hit("k", 3, now=100.0 + t) == 0
    assert ratelimit.hit("k", 3, now=110.0) > 0
    assert ratelimit.hit("k", 3, now=160.5) == 0                          # the first request left the window
    assert ratelimit.hit("k", 0, now=0) == 0                              # 0 disables the limit
    ratelimit.reset()
