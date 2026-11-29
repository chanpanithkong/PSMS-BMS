"""Login, logout, sessions, passwords, users and roles (FR-AUTH-001…013, BR-AUT-001)."""
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit, snapshot
from app.core.config import get_settings
from app.core.context import Actor
from app.core.errors import ApiError, not_found
from app.core.security import dummy_verify, hash_password, new_token, password_problems, token_hash, verify_password
from app.models.auth import AuthSession, Branch, Permission, Role, RolePermission, User, UserRole

_rate_lock = threading.Lock()
_attempts: dict[str, deque] = defaultdict(deque)


def check_rate(ip: str | None, username: str = "") -> None:
    """NFR-SEC-009: login attempts per minute — per (IP, username) and an IP-wide ceiling of 6× that limit
    (a shop counter shares one IP behind the frontend proxy). In-process; single API instance per worker."""
    limit = get_settings().login_rate_per_minute
    now = time.monotonic()
    keys = [(f"{ip or 'unknown'}|{username.strip().lower()}", limit), (f"{ip or 'unknown'}|*", limit * 6)]
    with _rate_lock:
        for key, lim in keys:
            q = _attempts[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= lim:
                raise ApiError(429, "RATE_LIMITED", "Too many sign-in attempts. Wait a minute and try again.")
        for key, _ in keys:
            _attempts[key].append(now)


def _anon(ip, ua, request_id, username=None) -> Actor:
    return Actor(user_id=None, username=username, branch_id=None, roles=[], ip=ip, user_agent=ua, request_id=request_id)


def login(db: Session, username: str, password: str, ip: str | None, ua: str | None, request_id: str | None):
    """Password step. Returns (user, token, csrf) for a session, or (user, None, challenge) when a second factor is
    needed (FR-AUTH-010)."""
    from app.services import mfa
    user, anon = _check_password(db, username, password, ip, ua, request_id)
    if mfa.enabled(user) or mfa.required_for(db, user):
        audit(db, anon, "auth.login.password_ok", entity_type="user", entity_id=user.id,
              after={"second_factor": "VERIFY" if mfa.enabled(user) else "ENROL"})
        return user, None, mfa.issue_challenge(user)
    token, csrf = open_session(db, user, anon, ip, ua)
    return user, token, csrf


def open_session(db: Session, user: User, anon: Actor, ip: str | None, ua: str | None, method: str = "PASSWORD"):
    s = get_settings()
    now = datetime.now(timezone.utc)
    user.failed_logins, user.locked_until, user.last_login_at = 0, None, now
    token, csrf = new_token(), new_token()
    sess = AuthSession(user_id=user.id, token_hash=token_hash(token), csrf_token=csrf, last_seen_at=now,
                       expires_at=now + timedelta(hours=s.session_absolute_hours), ip=ip, user_agent=(ua or "")[:300])
    db.add(sess)
    db.flush()
    audit(db, anon, "auth.login", entity_type="user", entity_id=user.id, after={"session_id": str(sess.id), "method": method})
    return token, csrf


def login_second_factor(db: Session, challenge: str, code: str | None, recovery_code: str | None, ip, ua, request_id):
    """Second step: a valid code (or, for a required user not yet enrolled, the enrolment code) opens the session."""
    from app.services import mfa
    user = mfa.read_challenge(db, challenge)
    check_rate(ip, "mfa:" + user.username)
    anon = _anon(ip, ua, request_id, user.username)
    anon.user_id, anon.branch_id = user.id, user.branch_id
    now = datetime.now(timezone.utc)
    if user.status != "ACTIVE" or (user.locked_until and user.locked_until > now):
        raise ApiError(401, "ACCOUNT_LOCKED", "Account is locked or inactive")
    recovery = None
    if mfa.enabled(user):
        method = mfa.check_code(db, user, code, recovery_code, anon)
    else:
        if not code:
            raise ApiError(422, "VALIDATION_ERROR", "Enter the 6-digit code from your authenticator app")
        recovery = mfa.finish_enrolment(db, anon, user, code)
        method = "TOTP_ENROLMENT"
    token, csrf = open_session(db, user, anon, ip, ua, method)
    return user, token, csrf, recovery


def _check_password(db: Session, username: str, password: str, ip, ua, request_id):
    check_rate(ip, username)
    s = get_settings()
    now = datetime.now(timezone.utc)
    user = db.execute(select(User).where(func.lower(User.username) == username.strip().lower())).scalar_one_or_none()
    anon = _anon(ip, ua, request_id, username[:80])
    generic = ApiError(401, "UNAUTHENTICATED", "Invalid username or password")
    if user is None:
        dummy_verify()
        audit(db, anon, "auth.login.failed", entity_type="user", outcome="FAILURE", after={"reason": "unknown user"})
        db.commit()
        raise generic
    anon.user_id, anon.branch_id = user.id, user.branch_id
    if user.locked_until and user.locked_until > now:
        audit(db, anon, "auth.login.locked", entity_type="user", entity_id=user.id, outcome="DENIED")
        db.commit()
        raise ApiError(401, "ACCOUNT_LOCKED", "Account is temporarily locked after repeated failed sign-ins")
    if not verify_password(user.password_hash, password):
        user.failed_logins += 1
        outcome = {"failed_logins": user.failed_logins}
        if user.failed_logins >= s.login_max_failures:
            user.locked_until = now + timedelta(minutes=s.login_lockout_minutes)
            user.failed_logins = 0
            audit(db, anon, "auth.lockout", entity_type="user", entity_id=user.id, outcome="LOCKED", after=outcome)
        audit(db, anon, "auth.login.failed", entity_type="user", entity_id=user.id, outcome="FAILURE", after=outcome)
        db.commit()
        raise generic
    if user.status != "ACTIVE":
        audit(db, anon, "auth.login.inactive", entity_type="user", entity_id=user.id, outcome="DENIED")
        db.commit()
        raise generic
    return user, anon


def logout(db: Session, actor: Actor, session_id: uuid.UUID) -> None:
    sess = db.get(AuthSession, session_id)
    if sess and sess.revoked_at is None:
        sess.revoked_at, sess.revoke_reason = datetime.now(timezone.utc), "LOGOUT"
    audit(db, actor, "auth.logout", entity_type="user", entity_id=actor.user_id)


def live_sessions_query(user_ids=None):
    """FR-AUTH-007: sessions that can still be used (not revoked, within absolute lifetime and idle timeout)."""
    from datetime import timedelta

    from app.core.config import get_settings
    now = datetime.now(timezone.utc)
    q = select(AuthSession).where(AuthSession.revoked_at.is_(None), AuthSession.expires_at > now,
                                  AuthSession.last_seen_at > now - timedelta(minutes=get_settings().session_idle_minutes))
    return q if user_ids is None else q.where(AuthSession.user_id.in_(user_ids))


def revoke_session(db: Session, actor: Actor, session_id: uuid.UUID, reason: str, *, current_id: uuid.UUID | None,
                   admin: bool) -> AuthSession:
    """End one session: your own other device, or (administrator) any user's session in your branches."""
    sess = db.execute(select(AuthSession).where(AuthSession.id == session_id).with_for_update()).scalar_one_or_none()
    owner = db.get(User, sess.user_id) if sess else None
    if sess is None or owner is None or (not admin and sess.user_id != actor.user_id) or \
            (admin and owner.branch_id not in actor.branch_ids):
        raise ApiError(404, "NOT_FOUND", "Session not found")
    if sess.id == current_id:
        raise ApiError(422, "VALIDATION_ERROR", "This is your current session; sign out instead")
    if sess.revoked_at is not None:
        raise ApiError(409, "INVALID_STATE", "Session already ended")
    sess.revoked_at, sess.revoke_reason = datetime.now(timezone.utc), "ADMIN_REVOKED" if admin else "USER_REVOKED"
    audit(db, actor, "auth.session_revoke", entity_type="user", entity_id=owner.id, reason=reason,
          after={"session": str(sess.id), "by_administrator": admin, "ip": str(sess.ip) if sess.ip else None})
    return sess


def revoke_all(db: Session, user_id: uuid.UUID, reason: str, except_id: uuid.UUID | None = None) -> int:
    now = datetime.now(timezone.utc)
    n = 0
    for sess in db.execute(select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))).scalars():
        if sess.id != except_id:
            sess.revoked_at, sess.revoke_reason = now, reason
            n += 1
    return n


def change_password(db: Session, actor: Actor, session_id: uuid.UUID, current: str, new: str) -> None:
    user = db.get(User, actor.user_id)
    if not verify_password(user.password_hash, current):
        audit(db, actor, "auth.password.change", entity_type="user", entity_id=user.id, outcome="FAILURE")
        db.commit()
        raise ApiError(422, "VALIDATION_ERROR", "Current password is incorrect",
                       errors=[{"field": "current_password", "message": "Incorrect password"}])
    problems = password_problems(new, user.username)
    if verify_password(user.password_hash, new):
        problems.append("New password must differ from the current password")
    if problems:
        raise ApiError(422, "VALIDATION_ERROR", "; ".join(problems),
                       errors=[{"field": "new_password", "message": p} for p in problems])
    user.password_hash = hash_password(new)
    user.must_change_password = False
    user.password_changed_at = datetime.now(timezone.utc)
    revoke_all(db, user.id, "PASSWORD_CHANGED", except_id=session_id)
    audit(db, actor, "auth.password.change", entity_type="user", entity_id=user.id)


# ------------------------------------------------------------------------------------------------ users


def _role_ids(db: Session, codes: list[str]) -> list[Role]:
    roles = db.execute(select(Role).where(Role.code.in_(codes), Role.is_active.is_(True))).scalars().all()
    missing = set(codes) - {r.code for r in roles}
    if missing:
        raise ApiError(422, "VALIDATION_ERROR", f"Unknown or inactive roles: {', '.join(sorted(missing))}")
    return roles


def _sensitive(db: Session, role_ids: list[uuid.UUID]) -> bool:
    return bool(db.execute(select(Permission.id).join(RolePermission, RolePermission.permission_id == Permission.id)
                           .where(RolePermission.role_id.in_(role_ids), Permission.is_sensitive.is_(True))).first())


def user_roles(db: Session, user_id: uuid.UUID) -> list[str]:
    return sorted(db.execute(select(Role.code).join(UserRole, UserRole.role_id == Role.id)
                             .where(UserRole.user_id == user_id)).scalars())


def create_user(db: Session, actor: Actor, username: str, display_name: str, email: str | None, roles: list[str],
                temporary_password: str, reason: str | None, branch_id: uuid.UUID | None = None) -> User:
    if db.execute(select(User.id).where(func.lower(User.username) == username.lower())).first():
        raise ApiError(409, "CONFLICT", "Username already exists", errors=[{"field": "username", "message": "Taken"}])
    problems = password_problems(temporary_password, username)
    if problems:
        raise ApiError(422, "VALIDATION_ERROR", "; ".join(problems),
                       errors=[{"field": "temporary_password", "message": p} for p in problems])
    role_objs = _role_ids(db, roles)
    if _sensitive(db, [r.id for r in role_objs]) and not (reason and reason.strip()):
        raise ApiError(422, "VALIDATION_ERROR", "A reason is required when granting roles with sensitive permissions",
                       errors=[{"field": "reason", "message": "Required"}])
    user = User(branch_id=branch_id or actor.branch_id, username=username.strip(), display_name=display_name.strip(),
                email=email, password_hash=hash_password(temporary_password), status="ACTIVE",
                must_change_password=True, created_by=actor.user_id)
    db.add(user)
    db.flush()
    for r in role_objs:
        db.add(UserRole(user_id=user.id, role_id=r.id, assigned_by=actor.user_id, reason=reason))
    audit(db, actor, "user.create", entity_type="user", entity_id=user.id,
          after={**snapshot(user, ["username", "display_name", "email", "status", "branch_id"]), "roles": roles}, reason=reason)
    _notify_sensitive(db, actor, user, roles, role_objs)
    return user


def _notify_sensitive(db, actor, user, roles, role_objs):
    from app.services import notifications
    if _sensitive(db, [r.id for r in role_objs]):
        notifications.notify_permission(db, user.branch_id, "policy.approve", "SYSTEM",
                                        f"Sensitive roles granted to {user.username}", ", ".join(roles),
                                        link=f"/settings/users/{user.id}", exclude=[actor.user_id])


def _active_sysadmins(db: Session) -> int:
    return db.execute(select(func.count(func.distinct(User.id))).join(UserRole, UserRole.user_id == User.id)
                      .join(Role, Role.id == UserRole.role_id).where(Role.code == "SYSADMIN", User.status == "ACTIVE")).scalar()


def update_user(db: Session, actor: Actor, user_id: uuid.UUID, *, display_name=None, email=None, roles=None,
                reason=None, row_version: int | None = None) -> User:
    user = db.execute(select(User).where(User.id == user_id).with_for_update()).scalar_one_or_none()
    if user is None or user.branch_id not in actor.branch_ids:
        raise not_found("User")
    if row_version is not None and row_version != user.row_version:
        raise ApiError(409, "STALE_VERSION", "The user was changed by someone else. Reload and try again.")
    before = {**snapshot(user, ["display_name", "email", "status"]), "roles": user_roles(db, user.id)}
    if display_name is not None:
        user.display_name = display_name.strip()
    if email is not None:
        user.email = email or None
    if roles is not None:
        if user.id == actor.user_id:
            raise ApiError(403, "PERMISSION_DENIED", "You cannot change your own roles (BR-AUT-001)", rule_id="BR-AUT-001")
        role_objs = _role_ids(db, roles)
        if not reason or not reason.strip():
            raise ApiError(422, "VALIDATION_ERROR", "A reason is required for role changes",
                           errors=[{"field": "reason", "message": "Required"}])
        removing_sysadmin = "SYSADMIN" in before["roles"] and "SYSADMIN" not in roles
        if removing_sysadmin and user.status == "ACTIVE" and _active_sysadmins(db) <= 1:
            raise ApiError(422, "BUSINESS_RULE_VIOLATION", "At least one active SYSADMIN must remain", rule_id="BR-AUT-001")
        for ur in db.execute(select(UserRole).where(UserRole.user_id == user.id)).scalars():
            db.delete(ur)
        db.flush()
        for r in role_objs:
            db.add(UserRole(user_id=user.id, role_id=r.id, assigned_by=actor.user_id, reason=reason))
        revoke_all(db, user.id, "ROLES_CHANGED")   # FR-AUTH-006 AC3: cached authorisation revoked immediately
        _notify_sensitive(db, actor, user, roles, role_objs)
    user.row_version += 1
    after = {**snapshot(user, ["display_name", "email", "status"]), "roles": roles if roles is not None else before["roles"]}
    audit(db, actor, "user.update", entity_type="user", entity_id=user.id, before=before, after=after, reason=reason)
    return user


def set_status(db: Session, actor: Actor, user_id: uuid.UUID, status: str, reason: str) -> User:
    user = db.execute(select(User).where(User.id == user_id).with_for_update()).scalar_one_or_none()
    if user is None or user.branch_id not in actor.branch_ids:
        raise not_found("User")
    if not reason or not reason.strip():
        raise ApiError(422, "VALIDATION_ERROR", "A reason is required", errors=[{"field": "reason", "message": "Required"}])
    if user.id == actor.user_id:
        raise ApiError(403, "PERMISSION_DENIED", "You cannot change your own account status")
    before = user.status
    if status == "INACTIVE":
        if "SYSADMIN" in user_roles(db, user.id) and user.status == "ACTIVE" and _active_sysadmins(db) <= 1:
            raise ApiError(422, "BUSINESS_RULE_VIOLATION", "The last active SYSADMIN cannot be deactivated",
                           rule_id="BR-AUT-001")
        user.status = "INACTIVE"
        revoke_all(db, user.id, "DEACTIVATED")
        action = "user.deactivate"
    elif status == "ACTIVE":
        user.status, user.failed_logins, user.locked_until = "ACTIVE", 0, None
        action = "user.activate"
    else:
        raise ApiError(422, "VALIDATION_ERROR", "Status must be ACTIVE or INACTIVE")
    user.row_version += 1
    audit(db, actor, action, entity_type="user", entity_id=user.id, before={"status": before},
          after={"status": user.status}, reason=reason)
    return user


def unlock(db: Session, actor: Actor, user_id: uuid.UUID, reason: str) -> User:
    user = db.get(User, user_id)
    if user is None or user.branch_id not in actor.branch_ids:
        raise not_found("User")
    user.failed_logins, user.locked_until = 0, None
    audit(db, actor, "user.unlock", entity_type="user", entity_id=user.id, reason=reason)
    return user


def admin_reset_password(db: Session, actor: Actor, user_id: uuid.UUID, temporary_password: str, reason: str) -> User:
    user = db.get(User, user_id)
    if user is None or user.branch_id not in actor.branch_ids:
        raise not_found("User")
    if user.id == actor.user_id:
        raise ApiError(403, "PERMISSION_DENIED", "Use change password for your own account")
    problems = password_problems(temporary_password, user.username)
    if problems:
        raise ApiError(422, "VALIDATION_ERROR", "; ".join(problems),
                       errors=[{"field": "temporary_password", "message": p} for p in problems])
    user.password_hash = hash_password(temporary_password)
    user.must_change_password = True
    user.failed_logins, user.locked_until = 0, None
    revoke_all(db, user.id, "PASSWORD_RESET")
    audit(db, actor, "user.password.reset", entity_type="user", entity_id=user.id, reason=reason)
    return user


# ------------------------------------------------------------------------------------------------ roles


def set_role_permissions(db: Session, actor: Actor, role_id: uuid.UUID, grants: list[dict], reason: str) -> Role:
    """grants: [{"code": "payment.reverse.approve", "max_amount": "500.00" | None}]"""
    from app.core.money import to_decimal
    role = db.get(Role, role_id)
    if role is None:
        raise not_found("Role")
    if role.code in user_roles(db, actor.user_id):
        raise ApiError(403, "PERMISSION_DENIED", "You cannot change permissions of a role you hold (BR-AUT-001)",
                       rule_id="BR-AUT-001")
    codes = [g["code"] for g in grants]
    perms = {p.code: p for p in db.execute(select(Permission).where(Permission.code.in_(codes))).scalars()}
    unknown = set(codes) - set(perms)
    if unknown:
        raise ApiError(422, "VALIDATION_ERROR", f"Unknown permissions: {', '.join(sorted(unknown))}")
    existing = {rp.permission_id: rp for rp in db.execute(select(RolePermission).where(RolePermission.role_id == role.id)).scalars()}
    id_to_code = {p.id: p.code for p in db.execute(select(Permission)).scalars()}
    before = {id_to_code[pid]: (str(rp.max_amount) if rp.max_amount is not None else None) for pid, rp in existing.items()}
    after = {g["code"]: (str(to_decimal(g["max_amount"])) if g.get("max_amount") not in (None, "") else None) for g in grants}
    added_sensitive = [c for c in after if c not in before and perms[c].is_sensitive]
    if (added_sensitive or before != after) and not (reason and reason.strip()):
        raise ApiError(422, "VALIDATION_ERROR", "A reason is required for permission changes")
    for pid, rp in existing.items():
        if id_to_code[pid] not in after:
            db.delete(rp)
    for code, band in after.items():
        p = perms[code]
        if p.id in existing:
            existing[p.id].max_amount = to_decimal(band) if band is not None else None
        else:
            db.add(RolePermission(role_id=role.id, permission_id=p.id, max_amount=to_decimal(band) if band else None,
                                  granted_by=actor.user_id, reason=reason))
    db.flush()
    # FR-AUTH-006 AC3: revoke sessions of holders when permissions are reduced
    if set(before) - set(after):
        for (uid,) in db.execute(select(UserRole.user_id).where(UserRole.role_id == role.id)).all():
            revoke_all(db, uid, "PERMISSIONS_CHANGED")
    audit(db, actor, "role.permissions", entity_type="role", entity_id=role.id, before=before, after=after, reason=reason)
    if added_sensitive:
        from app.services import notifications
        notifications.notify_permission(db, actor.branch_id, "policy.approve", "SYSTEM",
                                        f"Sensitive permissions granted to role {role.code}", ", ".join(added_sensitive),
                                        link="/settings/roles", exclude=[actor.user_id])
    return role


def create_role(db: Session, actor: Actor, code: str, name: str, description: str | None, copy_from: str | None,
                reason: str) -> Role:
    code = code.strip().upper()
    if db.execute(select(Role.id).where(Role.code == code)).first():
        raise ApiError(409, "CONFLICT", "Role code already exists")
    role = Role(code=code, name=name, description=description, is_system=False)
    db.add(role)
    db.flush()
    if copy_from:
        src = db.execute(select(Role).where(Role.code == copy_from)).scalar_one_or_none()
        if src is None:
            raise ApiError(422, "VALIDATION_ERROR", "Template role not found")
        for rp in db.execute(select(RolePermission).where(RolePermission.role_id == src.id)).scalars():
            db.add(RolePermission(role_id=role.id, permission_id=rp.permission_id, max_amount=rp.max_amount,
                                  granted_by=actor.user_id, reason=f"Copied from {copy_from}: {reason}"))
    audit(db, actor, "role.create", entity_type="role", entity_id=role.id, after={"code": code, "copy_from": copy_from},
          reason=reason)
    return role


def branch_of(db: Session, actor: Actor) -> Branch:
    return db.get(Branch, actor.branch_id)


# ------------------------------------------------------------------------------------------------ self-service reset


def _token_hash(token: str) -> str:
    import hashlib
    import hmac
    return hmac.new(get_settings().secret_key.encode() or b"dev", token.encode(), hashlib.sha256).hexdigest()


def reset_available() -> bool:
    """Self-service reset is offered only when email can actually be sent and links can be built (FR-AUTH-004)."""
    from app.services import messaging
    return messaging.enabled("EMAIL") and bool(get_settings().public_base_url)


def request_password_reset(db: Session, identifier: str, ip: str | None, ua: str | None, request_id: str | None) -> None:
    """FR-AUTH-004: send a single-use, time-limited link to the user's email. The answer never reveals whether the
    account exists, has an email or is active (no account enumeration)."""
    import secrets
    from app.models.system import PasswordResetToken
    from app.services import messaging
    check_rate(ip, "reset:" + identifier)
    anon = _anon(ip, ua, request_id, identifier[:80])
    if not reset_available():
        return
    ident = identifier.strip().lower()
    user = db.execute(select(User).where((func.lower(User.username) == ident) | (func.lower(User.email) == ident))).scalars().first()
    if user is None or user.status != "ACTIVE" or not user.email:
        audit(db, anon, "auth.password_reset.request", outcome="FAILURE", after={"identifier": identifier[:80]})
        return
    s = get_settings()
    now = datetime.now(timezone.utc)
    for old in db.execute(select(PasswordResetToken).where(PasswordResetToken.user_id == user.id,
                                                           PasswordResetToken.used_at.is_(None))).scalars():
        old.used_at = now                                        # a newer link replaces any earlier one
    token = secrets.token_urlsafe(32)
    db.add(PasswordResetToken(user_id=user.id, token_hash=_token_hash(token), expires_at=now + timedelta(minutes=s.password_reset_minutes),
                              requested_ip=(ip or "")[:64] or None))
    link = f"{s.public_base_url.rstrip('/')}/reset-password?token={token}"
    km = user.preferred_language == "km"
    subject = "កំណត់ពាក្យសម្ងាត់ PSMS ឡើងវិញ" if km else "Reset your PSMS password"
    if km:
        lines = [f"សួស្តី {user.display_name},", "",
                 f"មានការស្នើកំណត់ពាក្យសម្ងាត់សម្រាប់គណនី {user.username}។ "
                 f"បើកតំណខាងក្រោមក្នុងរយៈពេល {s.password_reset_minutes} នាទី (ប្រើបានតែម្ដង)៖", "", link, "",
                 "ប្រសិនបើអ្នកមិនបានស្នើ សូមមិនអើពើអ៊ីមែលនេះ ហើយប្រាប់អ្នកគ្រប់គ្រងប្រព័ន្ធ។"]
    else:
        lines = [f"Hello {user.display_name},", "",
                 f"Someone asked to reset the password for {user.username}. Open this link within "
                 f"{s.password_reset_minutes} minutes; it works once:", "", link, "",
                 "If you did not ask for this, ignore this email and tell your system administrator."]
    body = "\n".join(lines)
    messaging.queue(db, channel="EMAIL", purpose="PASSWORD_RESET", recipient=user.email, subject=subject, body=body,
                    language=user.preferred_language, branch_id=user.branch_id, user_id=user.id)
    audit(db, Actor(user_id=user.id, username=user.username, branch_id=user.branch_id, roles=[], ip=ip, user_agent=ua,
                    request_id=request_id), "auth.password_reset.request", entity_type="user", entity_id=user.id)


def confirm_password_reset(db: Session, token: str, new_password: str, ip, ua, request_id) -> None:
    from app.models.system import PasswordResetToken
    check_rate(ip, "reset-confirm")
    now = datetime.now(timezone.utc)
    t = db.execute(select(PasswordResetToken).where(PasswordResetToken.token_hash == _token_hash(token))
                   .with_for_update()).scalar_one_or_none()
    anon = _anon(ip, ua, request_id)
    if t is None or t.used_at is not None or t.expires_at <= now:
        audit(db, anon, "auth.password_reset.confirm", outcome="FAILURE")
        db.commit()
        raise ApiError(400, "VALIDATION_ERROR", "This reset link is invalid, already used or expired. Ask for a new one.",
                       rule_id="FR-AUTH-004")
    user = db.get(User, t.user_id)
    if user.status != "ACTIVE":
        raise ApiError(400, "VALIDATION_ERROR", "This reset link is invalid, already used or expired. Ask for a new one.",
                       rule_id="FR-AUTH-004")
    problems = password_problems(new_password, user.username)
    if verify_password(user.password_hash, new_password):
        problems.append("New password must differ from the current password")
    if problems:
        raise ApiError(422, "VALIDATION_ERROR", "; ".join(problems),
                       errors=[{"field": "new_password", "message": p} for p in problems])
    t.used_at = now
    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    user.password_changed_at = now
    user.failed_logins, user.locked_until = 0, None
    revoke_all(db, user.id, "PASSWORD_RESET")                   # FR-AUTH-004: all other sessions revoked
    audit(db, Actor(user_id=user.id, username=user.username, branch_id=user.branch_id, roles=[], ip=ip, user_agent=ua,
                    request_id=request_id), "auth.password_reset.confirm", entity_type="user", entity_id=user.id)

