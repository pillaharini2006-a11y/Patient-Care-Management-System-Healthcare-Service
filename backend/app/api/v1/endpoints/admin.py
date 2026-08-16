"""Admin-only account administration endpoints (BACKEND_ARCHITECTURE.md §2/§8).

Every route here requires `require_admin`. Per the permission matrix
(BACKEND_ARCHITECTURE.md §5), `users` administration is
admin-full/doctor-none/patient-none — Layer 1 alone is sufficient and no
per-row `ensure_owner` check applies (docs/AUTHORIZATION_GUIDE.md §1).
Thin controllers only: each endpoint resolves dependencies, calls one
`UserService` method, and returns a response schema.
"""

from __future__ import annotations

import uuid as uuid_pkg

from fastapi import APIRouter, Depends, status

from app.api.v1.deps import get_user_service, require_admin
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.user import AdminAccountCreateRequest, UserPublic, UserUpdateRequest
from app.services.user_service import UserService
from app.utils.pagination import PaginationParams, pagination_params

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/users", response_model=PaginatedResponse[UserPublic])
def list_users(
    role: UserRole | None = None,
    is_active: bool | None = None,
    search: str | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    service: UserService = Depends(get_user_service),
) -> PaginatedResponse[UserPublic]:
    """List user accounts, optionally filtered by role/status/search text."""
    users, total = service.list_users(
        role=role, is_active=is_active, search=search, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[UserPublic](
        items=[UserPublic.from_model(user) for user in users],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/users/{user_uuid}", response_model=UserPublic)
def get_user(user_uuid: uuid_pkg.UUID, service: UserService = Depends(get_user_service)) -> UserPublic:
    """Fetch one user account by its public id."""
    return UserPublic.from_model(service.get_user(user_uuid))


@router.post("/users", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def create_admin_account(
    payload: AdminAccountCreateRequest, service: UserService = Depends(get_user_service)
) -> UserPublic:
    """Create a new administrator account.

    Doctor/patient accounts are not created here — see
    `AdminAccountCreateRequest`'s docstring for the module boundary.
    """
    return UserPublic.from_model(service.create_admin_account(payload))


@router.patch("/users/{user_uuid}", response_model=UserPublic)
def update_user(
    user_uuid: uuid_pkg.UUID,
    payload: UserUpdateRequest,
    service: UserService = Depends(get_user_service),
) -> UserPublic:
    """Update an account's basic fields (`full_name`, `email`)."""
    return UserPublic.from_model(service.update_user(user_uuid, payload))


@router.post("/users/{user_uuid}/deactivate", response_model=UserPublic)
def deactivate_user(
    user_uuid: uuid_pkg.UUID,
    current_user: User = Depends(require_admin),
    service: UserService = Depends(get_user_service),
) -> UserPublic:
    """Deactivate a user account and revoke all of its active sessions."""
    return UserPublic.from_model(service.deactivate_user(user_uuid, current_user=current_user))


@router.post("/users/{user_uuid}/reactivate", response_model=UserPublic)
def reactivate_user(
    user_uuid: uuid_pkg.UUID,
    current_user: User = Depends(require_admin),
    service: UserService = Depends(get_user_service),
) -> UserPublic:
    """Reactivate a previously deactivated user account."""
    return UserPublic.from_model(service.reactivate_user(user_uuid, current_user=current_user))
