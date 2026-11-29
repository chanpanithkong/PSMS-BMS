"""General API rate limit (NFR-SEC-009).

A sliding one-minute window per signed-in session (by a hash of the session cookie) or, without a session, per client
IP. In-process like the sign-in limiter: with several API workers each enforces its own window. The limit is
`API_RATE_PER_MINUTE` (default 300); 0 disables it. Sign-in has its own stricter limiter.
"""
import hashlib
import threading
import time
from collections import defaultdict, deque

_hits: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()
_last_sweep = [time.monotonic()]


def key_for(session_cookie: str | None, ip: str | None) -> str:
    if session_cookie:
        return "s:" + hashlib.sha256(session_cookie.encode()).hexdigest()[:32]
    return "ip:" + (ip or "unknown")


def hit(key: str, limit: int, now: float | None = None) -> int:
    """Record a request; return 0 when allowed, otherwise the seconds until the oldest request leaves the window."""
    if limit <= 0:
        return 0
    now = time.monotonic() if now is None else now
    with _lock:
        q = _hits[key]
        while q and now - q[0] >= 60:
            q.popleft()
        if len(q) >= limit:
            return max(1, int(60 - (now - q[0])) + 1)
        q.append(now)
        if now - _last_sweep[0] > 300:            # forget idle callers so the table stays small
            for k in [k for k, v in _hits.items() if not v or now - v[-1] >= 60]:
                del _hits[k]
            _last_sweep[0] = now
        return 0


def reset() -> None:
    with _lock:
        _hits.clear()
