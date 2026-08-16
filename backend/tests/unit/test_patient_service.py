"""Unit tests for PatientService — repository is mocked, no database required.

Verifies the Module 10 business rules: self-service updates never touch
`date_of_birth`, admin updates can, and both `list_patients`/`get_patient`
correctly delegate to the repository.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date, datetime, timezone
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import NotFoundError
from app.core.security import hash_password
from app.models.enums import BloodGroupType, GenderType, UserRole
from app.models.profile import PatientProfile
from app.models.user import User
from app.schemas.patient import PatientProfileAdminUpdate, PatientProfileSelfUpdate
from app.services.patient_service import PatientService


def _make_user(**overrides: object) -> User:
    defaults: dict[str, object] = {
        "full_name": "Jane Patient",
        "username": "janepatient",
        "email": "jane.patient@example.com",
        "hashed_password": hash_password("CorrectHorse123"),
        "role": UserRole.patient,
        "is_active": True,
    }
    defaults.update(overrides)
    user_id = defaults.pop("id", 1)
    user = User(**defaults)
    user.id = user_id
    user.uuid = uuid_pkg.uuid4()
    user.created_at = datetime.now(timezone.utc)
    return user


def _make_profile(*, user: User, **overrides: object) -> PatientProfile:
    defaults: dict[str, object] = {
        "user_id": user.id,
        "date_of_birth": date(1990, 1, 1),
        "gender": GenderType.female,
        "phone": None,
        "address": None,
        "blood_group": BloodGroupType.unknown,
        "emergency_contact_name": None,
        "emergency_contact_phone": None,
    }
    defaults.update(overrides)
    profile = PatientProfile(**defaults)
    profile.id = 1
    profile.uuid = uuid_pkg.uuid4()
    profile.created_at = datetime.now(timezone.utc)
    profile.user = user
    return profile


@pytest.fixture
def repo() -> MagicMock:
    return MagicMock()


@pytest.fixture
def service(repo: MagicMock) -> PatientService:
    return PatientService(patient_repository=repo)


class TestListPatients:
    def test_delegates_to_repository_list_filtered(self, service: PatientService, repo: MagicMock) -> None:
        repo.list_filtered.return_value = ([], 0)

        result = service.list_patients(search="jane", limit=20, offset=0)

        assert result == ([], 0)
        repo.list_filtered.assert_called_once_with(search="jane", limit=20, offset=0)


class TestGetPatient:
    def test_returns_the_matching_profile(self, service: PatientService, repo: MagicMock) -> None:
        profile = _make_profile(user=_make_user())
        repo.get_by_uuid.return_value = profile
        assert service.get_patient(profile.uuid) is profile

    def test_raises_not_found_for_unknown_uuid(self, service: PatientService, repo: MagicMock) -> None:
        repo.get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.get_patient(uuid_pkg.uuid4())


class TestGetMyProfile:
    def test_returns_the_callers_profile(self, service: PatientService, repo: MagicMock) -> None:
        user = _make_user()
        profile = _make_profile(user=user)
        repo.get_by_user_id.return_value = profile

        assert service.get_my_profile(current_user=user) is profile
        repo.get_by_user_id.assert_called_once_with(user.id)

    def test_raises_not_found_if_no_profile(self, service: PatientService, repo: MagicMock) -> None:
        user = _make_user()
        repo.get_by_user_id.return_value = None
        with pytest.raises(NotFoundError):
            service.get_my_profile(current_user=user)


class TestUpdateMyProfile:
    def test_applies_only_the_provided_fields(self, service: PatientService, repo: MagicMock) -> None:
        user = _make_user()
        profile = _make_profile(user=user, phone="555-0000")
        repo.get_by_user_id.return_value = profile

        updated = service.update_my_profile(PatientProfileSelfUpdate(phone="555-1111"), current_user=user)

        assert updated.phone == "555-1111"
        assert updated.date_of_birth == date(1990, 1, 1)  # unchanged

    def test_self_update_schema_has_no_date_of_birth_field(self) -> None:
        assert "date_of_birth" not in PatientProfileSelfUpdate.model_fields


class TestUpdatePatientProfileAdmin:
    def test_admin_can_change_date_of_birth(self, service: PatientService, repo: MagicMock) -> None:
        profile = _make_profile(user=_make_user())
        repo.get_by_uuid.return_value = profile

        updated = service.update_patient_profile(profile.uuid, PatientProfileAdminUpdate(date_of_birth=date(1985, 5, 5)))

        assert updated.date_of_birth == date(1985, 5, 5)

    def test_raises_not_found_for_unknown_uuid(self, service: PatientService, repo: MagicMock) -> None:
        repo.get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.update_patient_profile(uuid_pkg.uuid4(), PatientProfileAdminUpdate(phone="555-9999"))
