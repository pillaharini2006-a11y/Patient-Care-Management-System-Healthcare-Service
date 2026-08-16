"""Domain exception hierarchy and centralized HTTP error handling.

Reference: ARCHITECTURE.md §10, BACKEND_ARCHITECTURE.md §14.

Services raise these exceptions and carry no HTTP knowledge — a repository
or service never imports `fastapi.HTTPException`. `register_exception_handlers`
maps every domain exception, validation error, and unhandled exception onto
one consistent JSON error envelope: `{"error": {"code", "message", "request_id"}}`.
"""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger, request_id_ctx_var

logger = get_logger(__name__)


class AppError(Exception):
    """Base class for every domain exception raised by the service layer."""

    code: str = "APP_ERROR"
    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR

    def __init__(self, message: str) -> None:
        """Store the human-readable message; subclasses fix `code`/`status_code`."""
        self.message = message
        super().__init__(message)


class NotFoundError(AppError):
    """Raised when a requested entity does not exist."""

    code = "NOT_FOUND"
    status_code = status.HTTP_404_NOT_FOUND


class ConflictError(AppError):
    """Raised for state conflicts — e.g. a double-booked appointment slot."""

    code = "CONFLICT"
    status_code = status.HTTP_409_CONFLICT


class PermissionDeniedError(AppError):
    """Raised when the caller is authenticated but not authorized for the target object."""

    code = "PERMISSION_DENIED"
    status_code = status.HTTP_403_FORBIDDEN


class ValidationError(AppError):
    """Raised for business-rule validation failures that Pydantic cannot express."""

    code = "VALIDATION_ERROR"
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY


class AuthenticationError(AppError):
    """Raised for invalid credentials, expired/revoked tokens, or inactive accounts."""

    code = "AUTHENTICATION_ERROR"
    status_code = status.HTTP_401_UNAUTHORIZED


class ExternalServiceError(AppError):
    """Raised when a downstream dependency (LLM provider, S3, ...) fails."""

    code = "EXTERNAL_SERVICE_ERROR"
    status_code = status.HTTP_502_BAD_GATEWAY


class RateLimitExceededError(AppError):
    """Raised by services enforcing a finer-grained limit than the global middleware."""

    code = "RATE_LIMIT_EXCEEDED"
    status_code = status.HTTP_429_TOO_MANY_REQUESTS


def _error_envelope(code: str, message: str) -> dict[str, dict[str, str]]:
    """Build the shared `{"error": {...}}` response body, request-id-tagged."""
    return {"error": {"code": code, "message": message, "request_id": request_id_ctx_var.get()}}


def register_exception_handlers(app: FastAPI) -> None:
    """Register centralized handlers so every error response shares one envelope shape.

    Must be called once during `create_app()`, before the app starts serving.
    """

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        """Translate a domain exception into its mapped HTTP status + envelope."""
        logger.warning("app_error", code=exc.code, message=exc.message, path=request.url.path)
        return JSONResponse(status_code=exc.status_code, content=_error_envelope(exc.code, exc.message))

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        """Reshape FastAPI/Pydantic's verbose validation error into the shared envelope."""
        message = "; ".join(f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors())
        logger.warning("validation_error", detail=message, path=request.url.path)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_error_envelope("VALIDATION_ERROR", message),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        """Reshape a raw Starlette/FastAPI HTTPException into the shared envelope."""
        logger.warning("http_exception", status_code=exc.status_code, detail=exc.detail, path=request.url.path)
        return JSONResponse(status_code=exc.status_code, content=_error_envelope("HTTP_ERROR", str(exc.detail)))

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        """Catch-all: log the full traceback server-side, leak nothing to the client."""
        logger.error("unhandled_exception", path=request.url.path, exc_info=exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_envelope("INTERNAL_SERVER_ERROR", "An unexpected error occurred."),
        )
