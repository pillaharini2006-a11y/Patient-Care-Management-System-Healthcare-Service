"""Object-level authorization helpers (ARCHITECTURE.md §5, BACKEND_ARCHITECTURE.md §5 Layer 2).

Route-level RBAC (`app.api.v1.deps.require_role`) only answers "can this
role ever call this endpoint." It cannot stop a doctor from fetching
another doctor's patient by guessing an id — that check requires knowing
*which* object is being accessed, so it belongs in each service method,
not a route dependency. `ensure_owner` is the small, reusable primitive
every future service (appointments, medical records, ...) calls at the
point it loads a resource, so this check is never forgotten or
reimplemented inconsistently across modules.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.core.exceptions import PermissionDeniedError
from app.core.logging import get_logger
from app.models.enums import UserRole
from app.models.user import User

logger = get_logger(__name__)


def ensure_owner(
    *,
    current_user: User,
    resource_owner_user_id: int,
    resource_type: str,
    resource_id: int,
    bypass_roles: Iterable[UserRole] = (UserRole.admin,),
) -> None:
    """Enforce that `current_user` owns the resource, or holds a bypass role.

    Call this in a service method immediately after loading a resource and
    before returning or mutating it — e.g. a patient reading their own
    medical record, or (once doctor-patient assignment exists) a doctor
    reading a record for a patient they treat.

    Args:
        current_user: The authenticated caller.
        resource_owner_user_id: `users.id` of the resource's owner (e.g.
            the `user_id` behind a `patient_profiles`/`doctor_profiles` row).
        resource_type: Human-readable entity name, for the log line only
            (e.g. `"medical_record"`).
        resource_id: The resource's internal id, for the log line only.
        bypass_roles: Roles that may access any resource regardless of
            ownership. Defaults to admin-only; callers needing a
            "doctor may access their own patients" rule perform that
            relationship check themselves and only fall back to this
            function for the direct-ownership case.

    Raises:
        PermissionDeniedError: If `current_user` neither owns the resource
            nor holds one of `bypass_roles`.
    """
    if current_user.role in bypass_roles:
        return
    if current_user.id == resource_owner_user_id:
        return

    logger.warning(
        "object_level_authorization_denied",
        user_id=current_user.id,
        role=current_user.role.value,
        resource_type=resource_type,
        resource_id=resource_id,
    )
    raise PermissionDeniedError(f"You do not have permission to access this {resource_type}")
