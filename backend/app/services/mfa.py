"""Multi-factor authentication (FR-AUTH-010).

Sign-in for a user with MFA, or whose role requires it, is two steps: the password returns a short-lived signed
challenge instead of a session, and only a valid TOTP or recovery code turns the challenge into a session (AC1).
A required-but-not-enrolled user enrols inside that second step, so no session ever exists without a code.
Secrets are encrypted at rest; recovery codes are stored only as keyed hashes and are single-use (AC2).
"""
import base64
import hashlib
import hmac
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core import totp
from app.core.audit import audit
from app.core.config import get_settings
from app.core.context import Actor
from app.core.errors import ApiError
from app.core.security import _secret, decrypt, encrypt, keyed_hash, verify_password
from app.models.auth import User

CHALLENGE_SECONDS = 300


def required_for(db: Session, user: User) -> bool:
    from app.core.deps import load_permissions
    from app.services import settings as settings_svc
    roles = set(settings_svc.get(db, "auth.mfa_required_roles", []) or [])
    if not roles:
        return False
    return bool(roles & set(load_permissions(db, user.id)[0]))


def enabled(user: User) -> bool:
    return user.mfa_secret_enc is not None


# ------------------------------------------------------------------------------------------------ challenge
def _sig(user: User, body: str) -> str:
    # bound to the password and MFA state, so a challenge dies once used (last step / recovery codes change)
    bind = (f"{body}|{user.password_hash[-24:]}|{user.mfa_enabled_at.isoformat() if user.mfa_enabled_at else '-'}"
            f"|{user.mfa_last_step}|{len(user.mfa_recovery_hashes or [])}")
    return hmac.new(_secret(), bind.encode(), hashlib.sha256).hexdigest()[:40]


def issue_challenge(user: User) -> str:
    body = f"{user.id}.{int(time.time()) + CHALLENGE_SECONDS}"
    return base64.urlsafe_b64encode(f"{body}.{_sig(user, body)}".encode()).decode().rstrip("=")


def read_challenge(db: Session, token: str) -> User:
    bad = ApiError(401, "MFA_CHALLENGE_INVALID", "The sign-in step has expired. Enter your password again.")
    try:
        uid, exp, sig = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode().split(".")
        user = db.get(User, uuid.UUID(uid))
    except Exception:
        raise bad from None
    if user is None or int(exp) < time.time() or not hmac.compare_digest(sig, _sig(user, f"{uid}.{exp}")):
        raise bad
    return user


# ------------------------------------------------------------------------------------------------ codes
def _hash_recovery(code: str) -> str:
    return keyed_hash("mfa-recovery:" + code.replace("-", ""))


def _new_recovery(user: User) -> list[str]:
    codes = totp.new_recovery_codes()
    user.mfa_recovery_hashes = [_hash_recovery(c) for c in codes]
    return codes


def check_code(db: Session, user: User, code: str | None, recovery_code: str | None, actor: Actor) -> str:
    """Verify a TOTP (or single-use recovery) code for an enrolled user. Returns the method used."""
    if code:
        step = totp.verify(decrypt(user.mfa_secret_enc), code, user.mfa_last_step)
        if step is not None:
            user.mfa_last_step = step
            return "TOTP"
    elif recovery_code:
        h = _hash_recovery("".join(recovery_code.split()).upper())
        if h in (user.mfa_recovery_hashes or []):
            user.mfa_recovery_hashes = [x for x in user.mfa_recovery_hashes if x != h]
            audit(db, actor, "auth.mfa.recovery_used", entity_type="user", entity_id=user.id,
                  after={"remaining": len(user.mfa_recovery_hashes)})
            return "RECOVERY"
    _failed(db, user, actor)


def _failed(db: Session, user: User, actor: Actor):
    s = get_settings()
    user.failed_logins += 1
    if user.failed_logins >= s.login_max_failures:
        from datetime import timedelta
        user.locked_until = datetime.now(timezone.utc) + timedelta(minutes=s.login_lockout_minutes)
        user.failed_logins = 0
        audit(db, actor, "auth.lockout", entity_type="user", entity_id=user.id, outcome="LOCKED")
    audit(db, actor, "auth.mfa.failed", entity_type="user", entity_id=user.id, outcome="FAILURE")
    db.commit()
    raise ApiError(401, "MFA_CODE_INVALID", "The code is not valid. Use the current code from your authenticator app.")


# ------------------------------------------------------------------------------------------------ enrolment
def start_enrolment(db: Session, actor: Actor, user: User) -> dict:
    secret = totp.new_secret()
    user.mfa_pending_secret_enc = encrypt(secret)
    audit(db, actor, "auth.mfa.setup_started", entity_type="user", entity_id=user.id)
    uri = totp.otpauth_uri(secret, user.username)
    return {"secret": " ".join(secret[i:i + 4] for i in range(0, len(secret), 4)), "otpauth_uri": uri, "qr_svg": _qr(uri)}


def _qr(uri: str) -> str | None:
    """QR code of the setup link as an SVG data URI, for scanning with an authenticator app."""
    try:
        import segno
    except ImportError:                       # optional dependency; the typed key still works
        return None
    return segno.make(uri, error="m").svg_data_uri(scale=5, border=2, dark="#1F2A2E")


def finish_enrolment(db: Session, actor: Actor, user: User, code: str) -> list[str]:
    if user.mfa_pending_secret_enc is None:
        raise ApiError(409, "INVALID_STATE", "Start the authenticator setup first")
    secret = decrypt(user.mfa_pending_secret_enc)
    step = totp.verify(secret, code, None)
    if step is None:
        _failed(db, user, actor)
    user.mfa_secret_enc, user.mfa_pending_secret_enc = encrypt(secret), None
    user.mfa_enabled_at, user.mfa_last_step = datetime.now(timezone.utc), step
    codes = _new_recovery(user)
    audit(db, actor, "auth.mfa.enabled", entity_type="user", entity_id=user.id)
    return codes


def regenerate_recovery(db: Session, actor: Actor, user: User, code: str) -> list[str]:
    if not enabled(user):
        raise ApiError(409, "INVALID_STATE", "Two-step sign-in is not enabled")
    check_code(db, user, code, None, actor)
    codes = _new_recovery(user)
    audit(db, actor, "auth.mfa.recovery_regenerated", entity_type="user", entity_id=user.id)
    return codes


def _clear(user: User) -> None:
    user.mfa_secret_enc = user.mfa_pending_secret_enc = user.mfa_enabled_at = user.mfa_last_step = None
    user.mfa_recovery_hashes = []


def disable(db: Session, actor: Actor, user: User, password: str, code: str) -> None:
    if not enabled(user):
        raise ApiError(409, "INVALID_STATE", "Two-step sign-in is not enabled")
    if required_for(db, user):
        raise ApiError(422, "BUSINESS_RULE_VIOLATION", "Your role requires two-step sign-in; it cannot be turned off",
                       rule_id="FR-AUTH-010")
    if not verify_password(user.password_hash, password):
        raise ApiError(401, "UNAUTHENTICATED", "Password is incorrect")
    check_code(db, user, code, None, actor)
    _clear(user)
    audit(db, actor, "auth.mfa.disabled", entity_type="user", entity_id=user.id)


def admin_reset(db: Session, actor: Actor, user: User, reason: str) -> None:
    """Lost authenticator: the administrator clears MFA; the user enrols again at next sign-in (if required)."""
    from app.services import auth as auth_svc
    if user.id == actor.user_id:
        raise ApiError(403, "SELF_APPROVAL_NOT_ALLOWED", "Another administrator must reset your two-step sign-in",
                       rule_id="BR-AUT-002")
    _clear(user)
    n = auth_svc.revoke_all(db, user.id, "MFA_RESET")
    audit(db, actor, "auth.mfa.reset", entity_type="user", entity_id=user.id, reason=reason, after={"sessions_revoked": n})
