"""FastAPI application factory."""
import json
import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings
from app.core.errors import ApiError, api_error_handler, http_handler, unhandled_handler, validation_handler


class JsonFormatter(logging.Formatter):
    def format(self, record):
        data = {"ts": self.formatTime(record), "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        for k in ("request_id", "user_id", "path", "method", "status", "ms"):
            if hasattr(record, k):
                data[k] = getattr(record, k)
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        return json.dumps(data)


def configure_logging():
    h = logging.StreamHandler()
    h.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(logging.INFO)


access = logging.getLogger("psms.access")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        request.state.request_id = rid[:64]
        start = time.perf_counter()
        response = await call_next(request)
        ms = round((time.perf_counter() - start) * 1000, 1)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        response.headers.setdefault("Cache-Control", "no-store")
        if get_settings().secure_cookies:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        actor = getattr(request.state, "actor", None)
        access.info("request", extra={"request_id": request.state.request_id, "path": request.url.path,
                                      "method": request.method, "status": response.status_code, "ms": ms,
                                      "user_id": str(actor.user_id) if actor else None})
        return response


def create_app() -> FastAPI:
    s = get_settings()
    if s.is_production and (not s.secret_key or not s.id_encryption_key):
        raise RuntimeError("SECRET_KEY and ID_ENCRYPTION_KEY must be set in production")
    configure_logging()
    docs = s.expose_docs and not s.is_production
    app = FastAPI(title="Pawn Shop Management System API", version="1.0.0",
                  description="PSMS-SRS-001 v0.9 implementation. Money and rates are decimal strings.",
                  docs_url="/api/docs" if docs else None, redoc_url=None,
                  openapi_url="/api/openapi.json" if docs else None)
    app.add_middleware(RequestContextMiddleware)
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_handler)
    app.add_exception_handler(StarletteHTTPException, http_handler)
    app.add_exception_handler(Exception, unhandled_handler)
    from app.api.v1 import router as v1
    app.include_router(v1.api_router, prefix="/api/v1")
    from app.services import registry  # noqa: F401  (registers approval executors)
    return app


app = create_app()
