"""ARTEX FastAPI application entrypoint."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .api import ai as ai_api
from .api import assessments as assessments_api
from .api import accesscontrol as accesscontrol_api
from .api import blackbox as blackbox_api
from .api import discovery as discovery_api
from .api import operator as operator_api
from .api import jobs as jobs_api
from .api import phase4 as phase4_api
from .api import product as product_api
from .api import traffic as traffic_api
from .api import trinity as trinity_api
from .config import get_settings
from .db import SessionLocal, init_db
from .security.crypto import check_startup_key


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    # A container has no one to run alembic by hand, so it asks the API to
    # apply the chain (0001..head) before the first request is served.
    if s.run_migrations:
        from .migrate import upgrade_database

        upgrade_database(s.database_url)
    # `create_all` is a convenience for a throwaway SQLite file only. Every
    # Postgres database, and every production database, is built and upgraded by
    # the Alembic chain (see docs/POSTGRES.md), never by create_all.
    if s.env != "prod" and s.database_url.startswith("sqlite"):
        init_db()
    # A production deployment must have the evidence key before it serves one
    # request. A missing key is a startup error, never a silent fallback.
    check_startup_key(s)
    # Phase 6: a restart leaves nothing running. Mark those jobs failed with a
    # clear reason so an operator can re-queue them; queued jobs stay queued.
    from .runtime.jobs import recover_interrupted

    recover_interrupted()
    # Bootstrap-seed the designated operator if configured and absent.
    if s.operator_username and s.operator_password:
        from .auth.service import ensure_operator

        with SessionLocal() as session:
            ensure_operator(session, s.operator_username, s.operator_password)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="ARTEX — AI Security Research Intelligence",
        version=__version__,
        description="Authorized application-security assessment platform (ASRI multi-model core).",
        lifespan=lifespan,
    )

    # Browser CORS is opt-in per origin. The web app normally uses a same-origin
    # proxy, so the default list (local dev) is all that is needed.
    origins = get_settings().cors_origin_list
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

    # One error shape for the browser: {error: {code, message}}. The legacy
    # `detail` key stays so existing API clients and tests keep working.
    _CODES = {400: "bad_request", 401: "unauthorized", 403: "forbidden",
              404: "not_found", 409: "conflict", 422: "validation_error",
              429: "rate_limited", 503: "unavailable"}

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException):
        message = exc.detail if isinstance(exc.detail, str) else "request failed"
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": _CODES.get(exc.status_code, "error"),
                               "message": message},
                     "detail": exc.detail},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError):
        errors = exc.errors()
        first = errors[0] if errors else {}
        loc = ".".join(str(part) for part in first.get("loc", []))
        message = f"invalid request: {loc or 'body'}"
        fields = {
            ".".join(str(p) for p in e.get("loc", []) if p != "body") or "body":
            str(e.get("msg", "invalid value"))
            for e in errors
        }
        # `ctx` may hold exception objects; keep only JSON-safe parts.
        detail = [{k: e.get(k) for k in ("loc", "msg", "type")} for e in errors]
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "validation_error", "message": message},
                     "fields": fields,
                     "detail": detail},
        )

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok", "service": "artex", "version": __version__}

    app.include_router(assessments_api.router)
    app.include_router(ai_api.router)
    app.include_router(discovery_api.router)
    app.include_router(operator_api.router)
    app.include_router(accesscontrol_api.router)
    app.include_router(blackbox_api.router)
    app.include_router(product_api.router)
    app.include_router(phase4_api.router)
    app.include_router(jobs_api.router)
    app.include_router(trinity_api.router)
    app.include_router(traffic_api.router)
    return app


app = create_app()
