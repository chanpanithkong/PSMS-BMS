"""Authorisation matrix (NFR-SEC-002, TST authorisation): every role × every API route.

Each route's required permissions are read from its `require(...)` dependency (the `_psms_auth` tag), so new routes
are covered automatically. A role without the permission must be refused with 403 PERMISSION_DENIED before anything
else happens; a role with it must never get that refusal (placeholder ids then give 404/422). Without a session every
non-public route answers 401.
"""
import re
import uuid

from fastapi.routing import APIRoute

from app.core.permissions import PERMISSIONS

ROLE_USERS = {"OWNER": "owner", "MANAGER": "manager", "LOAN_OFFICER": "officer", "CASHIER": "cashier",
              "CUSTODIAN": "custodian", "ACCOUNTANT": "accountant", "AUDITOR": "auditor", "SYSADMIN": "admin"}
SKIP = re.compile(r"^/(auth|health)\b")


def _routes(app):
    def walk(routes):
        for r in routes:
            if isinstance(r, APIRoute):
                yield r
            else:
                sub = getattr(getattr(r, "original_router", None), "routes", None) or getattr(r, "routes", None)
                if sub:
                    yield from walk(sub)
    return list(walk(app.routes))


def _guards(dependant) -> list[str]:
    out = []
    for d in dependant.dependencies:
        tag = getattr(d.call, "_psms_auth", None)
        if tag:
            out.append(tag)
        elif getattr(d.call, "__name__", "") in ("authenticated", "public"):
            out.append(d.call.__name__)
        out += _guards(d)
    return out


def _allowed(guards: list[str], perms: set[str]) -> bool:
    for g in guards:
        if g.startswith("all:") and not all(p in perms for p in g[4:].split(",")):
            return False
        if g.startswith("any:") and not any(p in perms for p in g[4:].split(",")):
            return False
    return True


def _url(path: str) -> str:
    return "/api/v1" + re.sub(r"{([^}]+)}", lambda m: "x" if m.group(1) in ("key", "code") else str(uuid.uuid4()), path)


def _call(client, method: str, url: str):
    h = client._headers(method, str(uuid.uuid4()), None)
    return client.c.request(method, url, headers=h, json={} if method in ("POST", "PUT", "PATCH") else None)


def test_every_route_enforces_its_permissions(app, users, new_client):
    role_perms = {role: {p for p, (*_, roles) in PERMISSIONS.items() if role in roles} for role in ROLE_USERS}
    anonymous = new_client()
    wrong, checked = [], 0
    for r in _routes(app):
        if SKIP.search(r.path):
            continue
        guards = _guards(r.dependant)
        if "public" in guards:
            continue
        for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
            url = _url(r.path)
            a = _call(anonymous, method, url)
            if a.status_code != 401:
                wrong.append(f"anonymous {method} {r.path} -> {a.status_code}")
            for role, username in ROLE_USERS.items():
                resp = _call(users[username], method, url)
                denied = resp.status_code == 403 and resp.json().get("code") == "PERMISSION_DENIED"
                checked += 1
                if _allowed(guards, role_perms[role]) == denied:
                    wrong.append(f"{role} {method} {r.path} guards={guards} -> {resp.status_code} {resp.text[:120]}")
    assert checked > 1000, checked
    assert not wrong, "\n".join(wrong)
