"""/auth — sign in, sign out, current user, password change (SRS §9.2.1)."""
import uuid

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.common import Strict
from app.core.config import get_settings
from app.core.context import Actor
from app.core.db import get_db
from app.core.deps import CSRF_COOKIE, SESSION_COOKIE, authenticated, client_ip, load_permissions, public
from app.core.errors import ApiError
from app.models.auth import AuthSession, Branch, User
from app.services import auth as svc

router = APIRouter(prefix="/auth", tags=["Authentication"])


class LoginIn(Strict):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class PasswordChangeIn(Strict):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


def _me(db: Session, user: User) -> dict:
    roles, perms, bands = load_permissions(db, user.id)
    branch = db.get(Branch, user.branch_id)
    from app.services import settings as settings_svc
    return {
        "id": str(user.id), "username": user.username, "display_name": user.display_name, "email": user.email,
        "roles": roles, "permissions": sorted(perms), "must_change_password": user.must_change_password,
        "preferred_language": user.preferred_language,
        "branch": {"id": str(branch.id), "code": branch.code, "name": branch.name_en, "name_km": branch.name_km,
                   "default_currency": branch.default_currency},
        "business_date": settings_svc.business_date(db).isoformat(),
        "session_idle_minutes": get_settings().session_idle_minutes,
    }


def _set_cookies(response: Response, token: str, csrf: str):
    s = get_settings()
    common = {"secure": s.secure_cookies, "samesite": "lax", "path": "/",
              "max_age": s.session_absolute_hours * 3600}
    response.set_cookie(SESSION_COOKIE, token, httponly=True, **common)
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, **common)


@router.post("/login", dependencies=[Depends(public)])
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db, scope="function")):
    """Password step. With two-step sign-in (FR-AUTH-010) no session is created: the response carries a challenge
    for /auth/login/mfa, plus the authenticator setup key when the user must enrol first."""
    from app.services import mfa
    user, token, csrf = svc.login(db, body.username, body.password, client_ip(request),
                                  request.headers.get("user-agent"), getattr(request.state, "request_id", None))
    if token is None:
        if mfa.enabled(user):
            return {"mfa_required": True, "challenge": csrf}
        anon = Actor(user_id=user.id, username=user.username, branch_id=user.branch_id, roles=[], ip=client_ip(request))
        return {"mfa_enrolment_required": True, "challenge": csrf, "setup": mfa.start_enrolment(db, anon, user)}
    _set_cookies(response, token, csrf)
    return _me(db, user)


class ResetRequestIn(Strict):
    identifier: str = Field(min_length=1, max_length=200, description="Username or email address")


class ResetConfirmIn(Strict):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=1, max_length=256)


@router.get("/password-reset", dependencies=[Depends(public)])
def password_reset_status():
    """FR-AUTH-004: whether self-service reset by email is offered (email configured and a public address set)."""
    return {"available": svc.reset_available(), "link_minutes": get_settings().password_reset_minutes}


@router.post("/password-reset/request", status_code=202, dependencies=[Depends(public)])
def password_reset_request(body: ResetRequestIn, request: Request, db: Session = Depends(get_db, scope="function")):
    """Always answers the same way, whether or not the account exists (no account enumeration)."""
    svc.request_password_reset(db, body.identifier, client_ip(request), request.headers.get("user-agent"),
                               getattr(request.state, "request_id", None))
    return {"status": "If the account has an email address, a reset link has been sent."}


@router.post("/password-reset/confirm", status_code=204, dependencies=[Depends(public)])
def password_reset_confirm(body: ResetConfirmIn, request: Request, db: Session = Depends(get_db, scope="function")):
    svc.confirm_password_reset(db, body.token, body.new_password, client_ip(request), request.headers.get("user-agent"),
                               getattr(request.state, "request_id", None))
    return Response(status_code=204)


class MfaLoginIn(Strict):
    challenge: str = Field(min_length=10, max_length=400)
    code: str | None = Field(default=None, max_length=12)
    recovery_code: str | None = Field(default=None, max_length=20)


@router.post("/login/mfa", dependencies=[Depends(public)])
def login_mfa(body: MfaLoginIn, request: Request, response: Response, db: Session = Depends(get_db, scope="function")):
    user, token, csrf, recovery = svc.login_second_factor(db, body.challenge, body.code, body.recovery_code,
                                                          client_ip(request), request.headers.get("user-agent"),
                                                          getattr(request.state, "request_id", None))
    _set_cookies(response, token, csrf)
    return {**_me(db, user), **({"recovery_codes": recovery} if recovery else {})}


class MfaCodeIn(Strict):
    code: str = Field(min_length=6, max_length=12)


class MfaDisableIn(Strict):
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=6, max_length=12)


@router.get("/mfa")
def mfa_status(actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    from app.services import mfa
    u = db.get(User, actor.user_id)
    return {"enabled": mfa.enabled(u), "enabled_at": u.mfa_enabled_at, "required": mfa.required_for(db, u),
            "recovery_codes_left": len(u.mfa_recovery_hashes or []), "setup_in_progress": u.mfa_pending_secret_enc is not None}


@router.post("/mfa/setup")
def mfa_setup(actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    from app.services import mfa
    u = db.get(User, actor.user_id)
    if mfa.enabled(u):
        raise ApiError(409, "INVALID_STATE", "Two-step sign-in is already enabled")
    return mfa.start_enrolment(db, actor, u)


@router.post("/mfa/enable")
def mfa_enable(body: MfaCodeIn, request: Request, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    from app.services import mfa
    u = db.get(User, actor.user_id)
    codes = mfa.finish_enrolment(db, actor, u, body.code)
    svc.revoke_all(db, u.id, "MFA_ENABLED", except_id=request.state.session_id)    # other sessions predate MFA
    return {"recovery_codes": codes}


@router.post("/mfa/recovery-codes")
def mfa_recovery(body: MfaCodeIn, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    from app.services import mfa
    return {"recovery_codes": mfa.regenerate_recovery(db, actor, db.get(User, actor.user_id), body.code)}


@router.post("/mfa/disable", status_code=204)
def mfa_disable(body: MfaDisableIn, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    from app.services import mfa
    mfa.disable(db, actor, db.get(User, actor.user_id), body.password, body.code)
    return Response(status_code=204)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    svc.logout(db, actor, request.state.session_id)
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    response.status_code = 204
    return response


@router.get("/me")
def me(actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    return _me(db, db.get(User, actor.user_id))


class LanguageIn(Strict):
    language: str = Field(pattern="^(en|km)$")


class ProfileIn(Strict):
    display_name: str | None = Field(default=None, min_length=2, max_length=200)
    email: str | None = Field(default=None, max_length=200)


@router.patch("/me")
def update_profile(body: ProfileIn, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    """Users keep their own display name and email up to date (the email receives password-reset links, FR-AUTH-004).
    Username, roles and branch stay with the administrator."""
    import re
    from app.core.audit import audit
    u = db.get(User, actor.user_id)
    before = {"display_name": u.display_name, "email": u.email}
    if body.display_name is not None:
        u.display_name = " ".join(body.display_name.split())
    if body.email is not None:
        email = body.email.strip().lower() or None
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", email):
            raise ApiError(422, "VALIDATION_ERROR", "Enter a valid email address", errors=[{"field": "email", "message": "Enter a valid email address"}])
        u.email = email
    after = {"display_name": u.display_name, "email": u.email}
    if after != before:
        audit(db, actor, "user.profile_update", entity_type="user", entity_id=u.id, before=before, after=after)
    return _me(db, u)


@router.put("/me/language")
def set_language(body: LanguageIn, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    """FR-DOC-010: the user's interface language, kept across devices and sessions."""
    from app.core.audit import audit
    u = db.get(User, actor.user_id)
    if u.preferred_language != body.language:
        audit(db, actor, "user.language", entity_type="user", entity_id=u.id,
              before={"language": u.preferred_language}, after={"language": body.language})
        u.preferred_language = body.language
    return _me(db, u)


@router.post("/password/change", status_code=204)
def change_password(body: PasswordChangeIn, request: Request, actor: Actor = Depends(authenticated),
                    db: Session = Depends(get_db, scope="function")):
    svc.change_password(db, actor, request.state.session_id, body.current_password, body.new_password)
    return Response(status_code=204)


def session_row(r: AuthSession, current_id=None) -> dict:
    return {"id": str(r.id), "created_at": r.created_at.isoformat(), "last_seen_at": r.last_seen_at.isoformat(),
            "expires_at": r.expires_at.isoformat(), "ip": str(r.ip) if r.ip else None, "user_agent": r.user_agent,
            "is_current": r.id == current_id}


class SessionRevokeIn(Strict):
    reason: str = Field(min_length=3, max_length=500)


@router.get("/sessions")
def my_sessions(request: Request, actor: Actor = Depends(authenticated), db: Session = Depends(get_db, scope="function")):
    rows = db.execute(svc.live_sessions_query([actor.user_id]).order_by(AuthSession.created_at.desc())).scalars()
    return [session_row(r, request.state.session_id) for r in rows]


@router.post("/sessions/{session_id}/revoke", status_code=204)
def revoke_my_session(session_id: uuid.UUID, body: SessionRevokeIn, request: Request, actor: Actor = Depends(authenticated),
                      db: Session = Depends(get_db, scope="function")):
    """End one of your other sessions (for example a browser left signed in elsewhere)."""
    svc.revoke_session(db, actor, session_id, body.reason, current_id=request.state.session_id, admin=False)
    return Response(status_code=204)
