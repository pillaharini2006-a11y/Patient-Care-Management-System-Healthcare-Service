"""Unit test for `configure_logging`'s stdout/stderr UTF-8 reconfiguration —
a real bug found via live-MySQL AI-tool verification: on this Windows
environment `sys.stdout.encoding` defaults to `cp1252`, and structlog's
`PrintLoggerFactory` writes straight to it with no fallback, so logging an
exception whose text contains any character outside that codepage raised
`UnicodeEncodeError` *from inside the logging call*, turning an already-
handled exception into an unhandled crash of whatever request/tool-call
was being logged.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.core.config import Settings
from app.core.logging import configure_logging


def test_reconfigures_stdout_and_stderr_to_utf8_with_backslashreplace() -> None:
    settings = Settings(SECRET_KEY="test-secret-key-for-unit-tests-only-not-for-production-use")
    fake_stdout = MagicMock()
    fake_stderr = MagicMock()

    with patch("app.core.logging.sys.stdout", fake_stdout), patch("app.core.logging.sys.stderr", fake_stderr):
        configure_logging(settings)

    fake_stdout.reconfigure.assert_called_once_with(encoding="utf-8", errors="backslashreplace")
    fake_stderr.reconfigure.assert_called_once_with(encoding="utf-8", errors="backslashreplace")


def test_does_not_raise_if_a_stream_has_no_reconfigure_method() -> None:
    """Guards environments where stdout/stderr isn't a reconfigurable
    TextIOWrapper (e.g. replaced by some hosting environments) — must
    degrade to a no-op for that stream, never crash startup."""
    settings = Settings(SECRET_KEY="test-secret-key-for-unit-tests-only-not-for-production-use")

    class _NoReconfigure:
        def write(self, *args: object, **kwargs: object) -> None:
            pass

        def flush(self) -> None:
            pass

    with patch("app.core.logging.sys.stdout", _NoReconfigure()), patch("app.core.logging.sys.stderr", _NoReconfigure()):
        configure_logging(settings)  # must not raise
