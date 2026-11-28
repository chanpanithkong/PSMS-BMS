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
        "branch": {"id": str(branch.id), "code": branch.code, "name": branch.name_en, "default_currency": branch.default_currency},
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
    user, token, csrf = svc.login(db, body.username, body.password, client_ip(request),
                                  request.headers.get("user-agent"), getattr(request.state, "request_id", None))
    _set_cookies(response, token, csrf)
    return _me(db, user)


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
