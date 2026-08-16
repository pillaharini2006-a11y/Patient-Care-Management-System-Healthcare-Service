"""FastAPI application factory (BACKEND_ARCHITECTURE.md §0/§1/§3).

`create_app()` assembles middleware, exception handlers, and routers in one
place, so tests can build isolated app instances with dependency overrides
(ARCHITECTURE.md §2). The module-level `app` is the ASGI entrypoint used by
Uvicorn (`uvicorn app.main:app`, run with `backend/` as the working
directory) — there is no Gunicorn/Docker process manager in this build; a
single Uvicorn process is the deployment target (see the project's local-only
constraint noted in `docs/BACKEND_ARCHITECTURE.md`).
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_router
from app.core.config import Environment, Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.security import hash_password
from app.db.init_db import check_database_connection, seed_default_admin
from app.db.session import SessionLocal
from app.middleware.logging_middleware import RequestLoggingMiddleware
from app.middleware.rate_limit import limiter, rate_limit_exceeded_handler
from app.middleware.request_id import RequestIDMiddleware

logger = get_logger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Verify database connectivity, and seed a local dev admin, on startup.

    Logs and continues rather than crashing the process on a failed DB
    check — a single Uvicorn process is expected to come up even if
    Postgres briefly lags behind it (e.g. both started together on the same
    host); the failure is still loudly logged for operators to notice.

    Admin seeding only ever runs when `ENVIRONMENT=local` — staging/
    production must never auto-create an account with a known password;
    provisioning the first admin there is a deliberate, out-of-band
    operational step.
    """
    settings = get_settings()
    db = SessionLocal()
    try:
        check_database_connection(db)
        if settings.ENVIRONMENT == Environment.LOCAL:
            seed_default_admin(
                db,
                hash_password=hash_password,
                default_password=settings.DEFAULT_ADMIN_PASSWORD,
            )
    except SQLAlchemyError as exc:
        logger.error("database_startup_check_failed", error=str(exc))
    finally:
        db.close()
    yield


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and fully configure the FastAPI application instance.

    Args:
        settings: Optional pre-built `Settings` instance, for tests that
            need an isolated configuration. Defaults to the process-wide
            cached settings from `get_settings()`.

    Returns:
        A fully configured `FastAPI` application, ready to serve.
    """
    settings = settings or get_settings()
    configure_logging(settings)

    app = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.APP_VERSION,
        docs_url="/docs" if settings.ENABLE_DOCS else None,
        redoc_url="/redoc" if settings.ENABLE_DOCS else None,
        openapi_url="/openapi.json" if settings.ENABLE_DOCS else None,
        lifespan=_lifespan,
    )

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    register_exception_handlers(app)

    # Middleware execution order for incoming requests is the reverse of
    # `add_middleware` call order (the most recently added wraps outermost).
    # Adding innermost-first here gives the request-time order: RequestID ->
    # CORS -> Logging -> RateLimit -> route handler. AuthN is deliberately
    # NOT a global middleware — it's the per-route `get_current_user`
    # dependency in app.api.v1.deps, so public routes (e.g. /auth/login)
    # never pay a decode cost or require a token in the first place.
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestIDMiddleware)

    app.include_router(api_router, prefix=settings.API_V1_PREFIX)

    import os
    from fastapi.staticfiles import StaticFiles
    uploads_path = settings.LOCAL_UPLOAD_DIR
    os.makedirs(uploads_path, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=uploads_path), name="uploads")

    @app.get("/health", tags=["health"])
    async def health_check() -> dict[str, str]:
        """Liveness/readiness probe endpoint; has no database dependency."""
        return {
            "status": "ok",
            "environment": settings.ENVIRONMENT.value,
            "version": settings.APP_VERSION,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    logger.info("application_configured", environment=settings.ENVIRONMENT.value)
    return app


app = create_app()
