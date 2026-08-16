"""Shared pytest fixtures for the backend test suite.

These are unit-level fixtures only — no database connection is created or
required. Tests that would need a live PostgreSQL instance (repository
integration tests, full request/response API tests) are out of scope for
this environment, which has no reachable Postgres server; see
docs/DATABASE_DESIGN.md's verification notes for the same constraint
applied to the schema itself.
"""

from __future__ import annotations

import pytest

from app.core.config import Environment, Settings


@pytest.fixture
def settings() -> Settings:
    """A `Settings` instance safe for tests: explicit secret, short-lived tokens."""
    return Settings(
        ENVIRONMENT=Environment.TESTING,
        SECRET_KEY="test-secret-key-for-unit-tests-only-not-for-production-use",
        ACCESS_TOKEN_EXPIRE_MINUTES=15,
        REFRESH_TOKEN_EXPIRE_DAYS=7,
        REMEMBER_ME_REFRESH_TOKEN_EXPIRE_DAYS=30,
        PASSWORD_RESET_TOKEN_EXPIRE_MINUTES=30,
        MIN_PASSWORD_LENGTH=8,
    )
