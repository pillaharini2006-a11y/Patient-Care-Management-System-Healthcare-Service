"""Structured logging configuration (ARCHITECTURE.md §9).

Every log line is JSON in staging/production (machine-parseable for log
aggregation) and human-readable in local development. `request_id` is
stamped onto every event automatically via a contextvar that
`app.middleware.request_id.RequestIDMiddleware` populates per request, so
call sites never have to thread a request id through every function.
"""

from __future__ import annotations

import logging
import sys
from contextvars import ContextVar
from typing import Any

import structlog
from structlog.typing import EventDict, FilteringBoundLogger, Processor

request_id_ctx_var: ContextVar[str] = ContextVar("request_id", default="-")


def _inject_request_id(logger: logging.Logger, method_name: str, event_dict: EventDict) -> EventDict:
    """structlog processor: stamp every log event with the active request id."""
    event_dict["request_id"] = request_id_ctx_var.get()
    return event_dict


def configure_logging(settings: Any) -> None:
    """Initialize structlog + stdlib logging for the process.

    Call once, at application startup (`create_app()`), before any logger
    is used. Accepts `app.core.config.Settings` (typed loosely here to
    avoid a circular import between `core.config` and `core.logging`).
    """
    # On Windows, `sys.stdout.encoding` defaults to the console's legacy
    # codepage (observed: cp1252), not UTF-8. structlog's `PrintLoggerFactory`
    # writes straight to it with no fallback — a log line containing any
    # character outside that codepage (an accented patient name, a
    # traceback with a non-ASCII repr, ...) raises `UnicodeEncodeError`
    # *from inside the logging call itself*, turning a handled exception
    # into an unhandled crash of whatever request/tool-call was being
    # logged (found via a real exception's traceback during Module 18/20
    # AI-tool live verification). `errors="backslashreplace"` makes
    # logging itself unable to crash the process — worst case an
    # unencodable character prints as an escape sequence instead of
    # raising. A no-op on platforms already defaulting to UTF-8 (Linux/
    # macOS), and guarded since not every stream type supports
    # `reconfigure` (e.g. when stdout is replaced with a non-TextIOWrapper
    # in some hosting environments).
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    log_level = getattr(logging, settings.LOG_LEVEL)
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=log_level)

    shared_processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        _inject_request_id,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]
    renderer: Processor = (
        structlog.processors.JSONRenderer() if settings.LOG_JSON else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=[*shared_processors, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> FilteringBoundLogger:
    """Return a structlog logger bound with the given module name.

    Usage: `logger = get_logger(__name__)` at module scope.
    """
    return structlog.get_logger(name)
