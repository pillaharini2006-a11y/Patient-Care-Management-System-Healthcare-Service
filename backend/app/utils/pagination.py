"""Shared `limit`/`offset` pagination for list endpoints (BACKEND_ARCHITECTURE.md §11).

Every list endpoint depends on `pagination_params` rather than declaring
its own `limit`/`offset` query parameters, so bounds and defaults can't
drift between resources.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Query

DEFAULT_LIMIT = 20
MAX_LIMIT = 500


@dataclass(frozen=True)
class PaginationParams:
    """Validated `limit`/`offset` pair for one list request."""

    limit: int
    offset: int


def pagination_params(
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT, description="Maximum rows to return"),
    offset: int = Query(default=0, ge=0, description="Rows to skip"),
) -> PaginationParams:
    """FastAPI dependency resolving `?limit=&offset=` into `PaginationParams`.

    Args:
        limit: Maximum rows to return, clamped to `[1, MAX_LIMIT]`.
        offset: Rows to skip, clamped to `>= 0`.

    Returns:
        The validated pagination parameters for this request.
    """
    return PaginationParams(limit=limit, offset=offset)
