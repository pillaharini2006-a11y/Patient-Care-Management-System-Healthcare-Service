"""Unit tests for DoctorService — repositories are mocked, no database required.

Verifies the Module 9 business rules: doctor-account onboarding (+ its
triple uniqueness check: username/email/license), self-service vs.
admin-driven profile updates, and license-number conflict handling.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import ConflictError, NotFoundError
from app.core.security import hash_password, verify_password
from app.models.enums import UserRole
from app.models.profile import DoctorProfile
from app.models.user import User
from app.schemas.doctor import AdminDoctorCreateRequest, DoctorProfileAdminUpdate, DoctorProfileSelfUpdate
from app.services.doctor_service import DoctorService


def _make_user(**overrides: object) -> User:
    defaults: dict[str, object] = {
        "full_name": "Dr. Jane Doe",
        "username": "drjane",
        "email": "drjane@example.com",
        "hashed_password": hash_password("CorrectHorse123"),
        "role": UserRole.doctor,
        "is_active": True,
    }
    defaults.update(overrides)
    user_id = defaults.pop("id", 1)
    user = User(**defaults)
    user.id = user_id
    user.uuid = uuid_pkg.uuid4()
    user.created_at = datetime.now(timezone.utc)
    return user


def _make_profile(*, user: User, **overrides: object) -> DoctorProfile:
    defaults: dict[str, object] = {
        "user_id": user.id,
        "specialization": "Cardiology",
        "license_number": "LIC-123",
        "years_of_experience": 5,
        "consultation_fee": 100.0,
        "phone": None,
        "qualification": None,
        "bio": None,
    }
    defaults.update(overrides)
    profile = DoctorProfile(**defaults)
    profile.id = 1
    profile.uuid = uuid_pkg.uuid4()
    profile.created_at = datetime.now(timezone.utc)
    profile.user = user
    return profile


@pytest.fixture
def repos() -> dict[str, MagicMock]:
    mocks = {"doctors": MagicMock(), "users": MagicMock()}

    def _fake_create(instance: object) -> object:
        if getattr(instance, "id", None) is None:
            instance.id = 999
        instance.uuid = uuid_pkg.uuid4()
        instance.created_at = datetime.now(timezone.utc)
        return instance

    mocks["users"].create.side_effect = _fake_create
    mocks["users"].username_exists.return_value = False
    mocks["users"].email_exists.return_value = False
    mocks["doctors"].license_number_exists.return_value = False
    return mocks


@pytest.fixture
def service(repos: dict[str, MagicMock]) -> DoctorService:
    mock_email_service = MagicMock()
    mock_email_service.send_doctor_credentials_email.return_value = (True, "Sent")
    return DoctorService(
        doctor_repository=repos["doctors"],
        user_repository=repos["users"],
        email_service=mock_email_service,
    )



class TestListDoctors:
    def test_delegates_to_repository_list_filtered(self, service: DoctorService, repos: dict[str, MagicMock]) -> None:
        repos["doctors"].list_filtered.return_value = ([], 0)

        result = service.list_doctors(specialization="Cardio", search=None, limit=20, offset=0)

        assert result == ([], 0)
        repos["doctors"].list_filtered.assert_called_once_with(
            specialization="Cardio", search=None, limit=20, offset=0
        )


class TestGetDoctor:
    def test_returns_the_matching_profile(self, service: DoctorService, repos: dict[str, MagicMock]) -> None:
        profile = _make_profile(user=_make_user())
        repos["doctors"].get_by_uuid.return_value = profile
        assert service.get_doctor(profile.uuid) is profile

    def test_raises_not_found_for_unknown_uuid(self, service: DoctorService, repos: dict[str, MagicMock]) -> None:
        repos["doctors"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.get_doctor(uuid_pkg.uuid4())


class TestGetMyProfile:
    def test_returns_the_callers_profile(self, service: DoctorService, repos: dict[str, MagicMock]) -> None:
        user = _make_user()
        profile = _make_profile(user=user)
        repos["doctors"].get_by_user_id.return_value = profile

        assert service.get_my_profile(current_user=user) is profile
        repos["doctors"].get_by_user_id.assert_called_once_with(user.id)

    def test_raises_not_found_if_no_profile(self, service: DoctorService, repos: dict[str, MagicMock]) -> None:
        user = _make_user()
        repos["doctors"].get_by_user_id.return_value = None
        with pytest.raises(NotFoundError):
            service.get_my_profile(current_user=user)


class TestCreateDoctorAccount:
    def _payload(self, **overrides: object) -> AdminDoctorCreateRequest:
        defaults = dict(
            full_name="Dr. New Doctor",
            username="drnew",
            email="drnew@example.com",
            password="StrongPass123",
            specialization="Neurology",
            license_number="LIC-999",
        )
        defaults.update(overrides)
        return AdminDoctorCreateRequest(**defaults)

    def test_creates_user_and_profile_with_doctor_role(
        self, service: DoctorService, repos: dict[str, MagicMock]
    ) -> None:
        profile = service.create_doctor_account(self._payload())

        assert profile.specialization == "Neurology"
        assert profile.license_number == "LIC-999"
        assert profile.user.role == UserRole.doctor
        assert verify_password("StrongPass123", profile.user.hashed_password)
        repos["users"].db.add.assert_called_once()
        repos["users"].db.commit.assert_called_once()

    def test_rejects_duplicate_username(self, service: DoctorService, repos: dict[str, MagicMock]) -> None:
        repos["users"].username_exists.return_value = True
        with pytest.raises(ConflictError):
            service.create_doctor_account(self._payload())

    def test_rejects_duplicate_email(self, service: DoctorService, repos: dict[str, MagicMock]) -> None:
        repos["users"].email_exists.return_value = True
        with pytest.raises(ConflictError):
            service.create_doctor_account(self._payload())

    def test_rejects_duplicate_license_number(self, service: DoctorService, repos: dict[str, MagicMock]) -> None:
        repos["doctors"].license_number_exists.return_value = True
        with pytest.raises(ConflictError):
            service.create_doctor_account(self._payload())


class TestUpdateMyProfile:
    def test_applies_only_the_provided_fields(self, service: DoctorService, repos: dict[str, MagicMock]) -> None:
        user = _make_user()
        profile = _make_profile(user=user, specialization="Old Spec")
        repos["doctors"].get_by_user_id.return_value = profile

        updated = service.update_my_profile(DoctorProfileSelfUpdate(specialization="New Spec"), current_user=user)

        assert updated.specialization == "New Spec"
        assert updated.license_number == "LIC-123"  # unchanged

    def test_self_update_schema_has_no_license_number_field(self) -> None:
        assert "license_number" not in DoctorProfileSelfUpdate.model_fields


class TestUpdateDoctorProfileAdmin:
    def test_admin_can_change_license_number(self, service: DoctorService, repos: dict[str, MagicMock]) -> None:
        profile = _make_profile(user=_make_user())
        repos["doctors"].get_by_uuid.return_value = profile

        updated = service.update_doctor_profile(profile.uuid, DoctorProfileAdminUpdate(license_number="LIC-NEW"))

        assert updated.license_number == "LIC-NEW"

    def test_rejects_license_number_already_used_by_another_doctor(
        self, service: DoctorService, repos: dict[str, MagicMock]
    ) -> None:
        profile = _make_profile(user=_make_user())
        repos["doctors"].get_by_uuid.return_value = profile
        repos["doctors"].license_number_exists.return_value = True

        with pytest.raises(ConflictError):
            service.update_doctor_profile(profile.uuid, DoctorProfileAdminUpdate(license_number="LIC-TAKEN"))

    def test_allows_setting_license_number_to_its_own_current_value(
        self, service: DoctorService, repos: dict[str, MagicMock]
    ) -> None:
        profile = _make_profile(user=_make_user(), license_number="LIC-SAME")
        repos["doctors"].get_by_uuid.return_value = profile
        repos["doctors"].license_number_exists.return_value = True

        updated = service.update_doctor_profile(profile.uuid, DoctorProfileAdminUpdate(license_number="LIC-SAME"))
        assert updated.license_number == "LIC-SAME"

    def test_raises_not_found_for_unknown_uuid(self, service: DoctorService, repos: dict[str, MagicMock]) -> None:
        repos["doctors"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.update_doctor_profile(uuid_pkg.uuid4(), DoctorProfileAdminUpdate(bio="x"))
