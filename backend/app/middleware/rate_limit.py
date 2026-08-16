"""In-memory request rate limiting (BACKEND_ARCHITECTURE.md §3/§14, ARCHITECTURE.md §14).

Uses `slowapi` with its default in-memory storage rather than Redis: the
project's tech stack has no Redis, and the deployment target
(`ARCHITECTURE.md` §13 — a single Docker/EC2 instance) doesn't need a
shared counter across processes. If the deployment ever becomes
multi-instance, swap to `Limiter(storage_uri="redis://...")` — every call
site (`limiter.limit(...)` decorators, this module's `limiter` import)
stays unchanged.
"""

from __future__ import annotations

from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import get_settings
from app.core.logging import get_logger, request_id_ctx_var

logger = get_logger(__name__)
_settings = get_settings()

limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[f"{_settings.RATE_LIMIT_PER_MINUTE}/minute"],
)


async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Map a rate-limit breach onto the shared error envelope (ARCHITECTURE.md §10)."""
    logger.warning("rate_limit_exceeded", path=request.url.path, detail=str(exc.detail))
    return JSONResponse(
        status_code=429,
        content={
            "error": {
                "code": "RATE_LIMIT_EXCEEDED",
                "message": "Too many requests. Please try again shortly.",
                "request_id": request_id_ctx_var.get(),
            }
        },
    )
