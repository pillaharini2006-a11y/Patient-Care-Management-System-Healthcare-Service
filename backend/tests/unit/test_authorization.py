"""Unit tests for app.core.authorization.ensure_owner — object-level RBAC (Layer 2).

No database required: `ensure_owner` is a pure function over in-memory
`User` instances.
"""

from __future__ import annotations

import pytest

from app.core.authorization import ensure_owner
from app.core.exceptions import PermissionDeniedError
from app.models.enums import UserRole
from app.models.user import User


def _make_user(*, id: int, role: UserRole) -> User:
    user = User(
        full_name="Test User",
        username=f"user{id}",
        email=f"user{id}@example.com",
        hashed_password="irrelevant-for-this-test",
        role=role,
        is_active=True,
    )
    user.id = id
    return user


class TestEnsureOwner:
    """Direct-ownership checks (e.g. a patient reading their own record)."""

    def test_owner_may_access_their_own_resource(self) -> None:
        patient = _make_user(id=10, role=UserRole.patient)
        ensure_owner(current_user=patient, resource_owner_user_id=10, resource_type="medical_record", resource_id=1)

    def test_non_owner_is_denied(self) -> None:
        patient = _make_user(id=10, role=UserRole.patient)
        with pytest.raises(PermissionDeniedError):
            ensure_owner(current_user=patient, resource_owner_user_id=99, resource_type="medical_record", resource_id=1)

    def test_denial_message_names_the_resource_type(self) -> None:
        patient = _make_user(id=10, role=UserRole.patient)
        with pytest.raises(PermissionDeniedError) as exc_info:
            ensure_owner(current_user=patient, resource_owner_user_id=11, resource_type="appointment", resource_id=7)
        assert "appointment" in str(exc_info.value)


class TestEnsureOwnerBypassRoles:
    """Bypass-role behavior (default admin-only, and custom overrides)."""

    def test_admin_bypasses_ownership_by_default(self) -> None:
        admin = _make_user(id=1, role=UserRole.admin)
        ensure_owner(current_user=admin, resource_owner_user_id=99, resource_type="medical_record", resource_id=1)

    def test_doctor_is_not_bypassed_by_default(self) -> None:
        doctor = _make_user(id=5, role=UserRole.doctor)
        with pytest.raises(PermissionDeniedError):
            ensure_owner(current_user=doctor, resource_owner_user_id=99, resource_type="medical_record", resource_id=1)

    def test_patient_is_not_bypassed_by_default(self) -> None:
        patient = _make_user(id=5, role=UserRole.patient)
        with pytest.raises(PermissionDeniedError):
            ensure_owner(current_user=patient, resource_owner_user_id=99, resource_type="medical_record", resource_id=1)

    def test_custom_bypass_roles_are_honored(self) -> None:
        doctor = _make_user(id=5, role=UserRole.doctor)
        ensure_owner(
            current_user=doctor,
            resource_owner_user_id=99,
            resource_type="medical_record",
            resource_id=1,
            bypass_roles=(UserRole.admin, UserRole.doctor),
        )

    def test_empty_bypass_roles_denies_even_admin(self) -> None:
        """A caller can tighten the default — e.g. a resource only its
        direct owner may ever see, not even an admin."""
        admin = _make_user(id=1, role=UserRole.admin)
        with pytest.raises(PermissionDeniedError):
            ensure_owner(
                current_user=admin,
                resource_owner_user_id=99,
                resource_type="medical_record",
                resource_id=1,
                bypass_roles=(),
            )
