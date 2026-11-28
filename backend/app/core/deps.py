"""Authentication and authorisation dependencies (FR-AUTH-005/007/011, NFR-SEC-002/004).

Every non-public route declares `Depends(require("perm.code"))` or `Depends(authenticated)`; a test fails if any
route lacks one. Authorisation never depends on frontend state.
"""
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.context import Actor
from app.core.db import get_db
from app.core.errors import ApiError
from app.core.security import token_hash
from app.models.auth import AuthSession, Permission, Role, RolePermission, User, UserRole

SESSION_COOKIE = "psms_session"
CSRF_COOKIE = "psms_csrf"
CSRF_HEADER = "x-csrf-token"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
PASSWORD_CHANGE_ALLOWED = {"/api/v1/auth/me", "/api/v1/auth/password/change", "/api/v1/auth/logout"}

_tz_cache: dict = {"at": 0.0, "tz": None, "cutoff": None}


def _business_date(db: Session):
    from app.services import settings as settings_svc
    if time.monotonic() - _tz_cache["at"] > 60 or _tz_cache["tz"] is None:
        _tz_cache["tz"], _tz_cache["cutoff"] = settings_svc.business_timezone(db), settings_svc.get(db, "business.date_cutoff")
        _tz_cache["at"] = time.monotonic()
    return settings_svc.business_date_at(datetime.now(timezone.utc), _tz_cache["tz"], _tz_cache["cutoff"])


def load_permissions(db: Session, user_id: uuid.UUID) -> tuple[list[str], set[str], dict[str, Decimal | None]]:
    rows = db.execute(
        select(Role.code, Permission.code, RolePermission.max_amount)
        .join(UserRole, UserRole.role_id == Role.id)
        .outerjoin(RolePermission, RolePermission.role_id == Role.id)
        .outerjoin(Permission, Permission.id == RolePermission.permission_id)
        .where(UserRole.user_id == user_id, Role.is_active.is_(True))
    ).all()
    roles, perms, bands = set(), set(), {}
    for role, perm, band in rows:
        roles.add(role)
        if perm:
            perms.add(perm)
            if perm in bands:
                old = bands[perm]
                bands[perm] = None if (old is None or band is None) else max(old, band)
            else:
                bands[perm] = band
    return sorted(roles), perms, bands


def client_ip(request: Request) -> str | None:
    import ipaddress
    fwd = request.headers.get("x-forwarded-for")
    raw = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else None)
    try:
        return str(ipaddress.ip_address(raw)) if raw else None
    except ValueError:
        return None


def _actor_from_request(request: Request, db: Session) -> Actor:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise ApiError(401, "UNAUTHENTICATED", "Sign in required")
    s = get_settings()
    now = datetime.now(timezone.utc)
    sess = db.execute(select(AuthSession).where(AuthSession.token_hash == token_hash(token))).scalar_one_or_none()
    if sess is None or sess.revoked_at is not None or sess.expires_at <= now:
        raise ApiError(401, "UNAUTHENTICATED", "Session expired or revoked")
    if now - sess.last_seen_at > timedelta(minutes=s.session_idle_minutes):
        sess.revoked_at, sess.revoke_reason = now, "IDLE_TIMEOUT"
        db.commit()
        raise ApiError(401, "UNAUTHENTICATED", "Session timed out due to inactivity")
    user = db.get(User, sess.user_id)
    if user is None or user.status != "ACTIVE":
        raise ApiError(401, "UNAUTHENTICATED", "Account is not active")
    if request.method in UNSAFE:
        header = request.headers.get(CSRF_HEADER)
        if not header or header != sess.csrf_token or request.cookies.get(CSRF_COOKIE) != sess.csrf_token:
            raise ApiError(403, "CSRF_FAILED", "Missing or invalid CSRF token")
    if now - sess.last_seen_at > timedelta(seconds=30):
        sess.last_seen_at = now
    roles, perms, bands = load_permissions(db, user.id)
    if user.must_change_password and request.url.path not in PASSWORD_CHANGE_ALLOWED:
        raise ApiError(403, "PASSWORD_CHANGE_REQUIRED", "You must change your temporary password before continuing")
    bdate = _business_date(db)
    if s.app_env == "test" and request.headers.get("x-test-business-date"):   # automated tests only; ignored otherwise
        from datetime import date as _date
        bdate = _date.fromisoformat(request.headers["x-test-business-date"])
    actor = Actor(user_id=user.id, username=user.username, branch_id=user.branch_id, roles=roles, permissions=perms,
                  bands=bands, request_id=getattr(request.state, "request_id", None), ip=client_ip(request),
                  user_agent=request.headers.get("user-agent", "")[:300], business_date=bdate,
                  branch_ids=[user.branch_id])
    request.state.actor = actor
    request.state.session_id = sess.id
    return actor


def authenticated(request: Request, db: Session = Depends(get_db, scope="function")) -> Actor:
    return _actor_from_request(request, db)


authenticated._psms_auth = "authenticated"  # type: ignore[attr-defined]


def require(*perms: str, any_of: bool = False):
    """Dependency factory: requires all listed permissions (or any of them with any_of=True)."""
    def dep(request: Request, db: Session = Depends(get_db, scope="function")) -> Actor:
        actor = _actor_from_request(request, db)
        ok = any(actor.can(p) for p in perms) if any_of else all(actor.can(p) for p in perms)
        if not ok:
            from app.core.audit import audit
            sensitive = db.execute(select(Permission.code).where(Permission.code.in_(perms),
                                                                 Permission.is_sensitive.is_(True))).first()
            if sensitive:   # FR-AUTH-013: denied attempts on sensitive operations are audited
                audit(db, actor, "access.denied", entity_type="endpoint", entity_id=request.url.path[:60],
                      outcome="DENIED", after={"required": list(perms), "method": request.method})
                db.commit()
            raise ApiError(403, "PERMISSION_DENIED", f"Requires permission: {' or '.join(perms) if any_of else ', '.join(perms)}")
        return actor
    dep._psms_auth = ("any:" if any_of else "all:") + ",".join(perms)  # type: ignore[attr-defined]
    return dep


def public(request: Request) -> None:
    return None


public._psms_auth = "public"  # type: ignore[attr-defined]


def scoped(actor: Actor, branch_id) -> bool:
    return branch_id in actor.branch_ids


def idempotency_key(request: Request) -> str:
    key = request.headers.get("idempotency-key")
    if not key or not (8 <= len(key) <= 80):
        raise ApiError(428 if not key else 422, "IDEMPOTENCY_KEY_REQUIRED",
                       "An Idempotency-Key header (UUID) is required for this financial request")
    return key
