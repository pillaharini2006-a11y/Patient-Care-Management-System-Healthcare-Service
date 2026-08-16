"""Notification endpoints (Module 17). Route order: `/mine`, `/mine/read-all`,
`/unread-count` before `/{notification_uuid}/read`."""

from __future__ import annotations

import uuid as uuid_pkg

from fastapi import APIRouter, Depends, status

from app.api.v1.deps import get_current_user, get_notification_service, require_admin
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.notification import NotificationOut, SystemNotificationCreateRequest
from app.services.notification_service import NotificationService
from app.utils.pagination import PaginationParams, pagination_params

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/mine", response_model=PaginatedResponse[NotificationOut])
def list_my_notifications(
    unread_only: bool = False,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(get_current_user),
    service: NotificationService = Depends(get_notification_service),
) -> PaginatedResponse[NotificationOut]:
    items, total = service.list_mine(
        current_user=current_user, unread_only=unread_only, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[NotificationOut](
        items=[NotificationOut.from_model(n) for n in items], total=total, limit=pagination.limit, offset=pagination.offset
    )


@router.get("/unread-count")
def get_unread_count(
    current_user: User = Depends(get_current_user), service: NotificationService = Depends(get_notification_service)
) -> dict[str, int]:
    return {"unread_count": service.unread_count(current_user=current_user)}


@router.post("/mine/read-all")
def mark_all_read(
    current_user: User = Depends(get_current_user), service: NotificationService = Depends(get_notification_service)
) -> dict[str, int]:
    return {"marked_read": service.mark_all_read(current_user=current_user)}


@router.post("", response_model=NotificationOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
def create_system_alert(
    payload: SystemNotificationCreateRequest, service: NotificationService = Depends(get_notification_service)
) -> NotificationOut:
    """Send a targeted system alert to a specific user (admin-only)."""
    return NotificationOut.from_model(service.create_system_alert(payload.user_id, title=payload.title, message=payload.message))


@router.post("/{notification_uuid}/read", response_model=NotificationOut)
def mark_read(
    notification_uuid: uuid_pkg.UUID,
    current_user: User = Depends(get_current_user),
    service: NotificationService = Depends(get_notification_service),
) -> NotificationOut:
    return NotificationOut.from_model(service.mark_read(notification_uuid, current_user=current_user))
