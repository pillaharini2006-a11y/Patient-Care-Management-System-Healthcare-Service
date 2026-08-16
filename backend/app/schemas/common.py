"""Shared response envelopes reused across every list endpoint (BACKEND_ARCHITECTURE.md §9).

`PaginatedResponse[T]` is the one list-response shape in the API — no
endpoint returns a bare JSON array, so every client can page through
results the same way regardless of resource type.
"""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """A page of `items` plus enough metadata to fetch the next page."""

    items: list[T]
    total: int
    limit: int
    offset: int
