"""RFC 9457 Problem Details (SRS §9.1)."""
import logging
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("psms")

TITLES = {
    "VALIDATION_ERROR": "Validation failed",
    "BUSINESS_RULE_VIOLATION": "Business rule violated",
    "INSUFFICIENT_CASH": "Insufficient cash in session",
    "SESSION_NOT_OPEN": "Cashier session not open",
    "INVALID_STATE": "Invalid state for this action",
    "STALE_VERSION": "Record changed by another user",
    "POSSIBLE_DUPLICATE": "Possible duplicate",
    "APPROVAL_REQUIRED": "Approval required",
    "SELF_APPROVAL_NOT_ALLOWED": "Self-approval not allowed",
    "PERMISSION_DENIED": "Permission denied",
    "NOT_FOUND": "Not found",
    "RATE_LIMITED": "Too many requests",
    "UNAUTHENTICATED": "Authentication required",
    "ACCOUNT_LOCKED": "Account locked",
    "PASSWORD_CHANGE_REQUIRED": "Password change required",  # nosec B105 - an error title, not a secret
    "CSRF_FAILED": "CSRF validation failed",
    "IDEMPOTENCY_KEY_REUSED": "Idempotency key reused with a different request",
    "IDEMPOTENCY_KEY_REQUIRED": "Idempotency-Key header required",
    "REQUEST_IN_PROGRESS": "Request already in progress",
    "CONFLICT": "Conflict",
    "INTERNAL_ERROR": "Internal error",
}


class ApiError(Exception):
    def __init__(self, status: int, code: str, detail: str = "", *, rule_id: str | None = None,
                 errors: list[dict] | None = None, extra: dict[str, Any] | None = None):
        super().__init__(detail or code)
        self.status, self.code, self.detail = status, code, detail
        self.rule_id, self.errors, self.extra = rule_id, errors, extra or {}


def rule(rule_id: str, detail: str, status: int = 422, code: str = "BUSINESS_RULE_VIOLATION",
         errors: list[dict] | None = None, **extra) -> ApiError:
    return ApiError(status, code, detail, rule_id=rule_id, errors=errors, extra=extra)


def not_found(what: str = "Record") -> ApiError:
    return ApiError(404, "NOT_FOUND", f"{what} not found")


def invalid_state(detail: str) -> ApiError:
    return ApiError(409, "INVALID_STATE", detail)


def denied(detail: str = "You do not have permission for this action") -> ApiError:
    return ApiError(403, "PERMISSION_DENIED", detail)


def _problem(request: Request, status: int, code: str, detail: str, **fields) -> JSONResponse:
    body = {
        "type": f"https://psms.local/errors/{code.lower().replace('_', '-')}",
        "title": TITLES.get(code, code.replace("_", " ").title()),
        "status": status,
        "code": code,
        "detail": detail,
        "request_id": getattr(request.state, "request_id", None),
    }
    body.update({k: v for k, v in fields.items() if v is not None})
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


async def api_error_handler(request: Request, exc: ApiError):
    return _problem(request, exc.status, exc.code, exc.detail, rule_id=exc.rule_id, errors=exc.errors, **exc.extra)


async def validation_handler(request: Request, exc: RequestValidationError):
    errors = []
    for e in exc.errors():
        loc = [str(p) for p in e.get("loc", []) if p not in ("body", "query", "path")]
        errors.append({"field": ".".join(loc), "message": e.get("msg", "Invalid value")})
    return _problem(request, 422, "VALIDATION_ERROR", "One or more fields are invalid", errors=errors)


async def http_handler(request: Request, exc: StarletteHTTPException):
    code = {401: "UNAUTHENTICATED", 403: "PERMISSION_DENIED", 404: "NOT_FOUND", 405: "INVALID_STATE",
            429: "RATE_LIMITED"}.get(exc.status_code, "CONFLICT")
    return _problem(request, exc.status_code, code, str(exc.detail))


async def unhandled_handler(request: Request, exc: Exception):
    log.exception("unhandled error", extra={"request_id": getattr(request.state, "request_id", None)})
    return _problem(request, 500, "INTERNAL_ERROR", "An unexpected error occurred. Quote the request ID to support.")
