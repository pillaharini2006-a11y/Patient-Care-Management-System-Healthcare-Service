"""Unit tests for FileService — repositories/storage mocked, no filesystem/DB required."""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.models.enums import UserRole
from app.models.medical_record import MedicalRecord
from app.models.profile import DoctorProfile, PatientProfile
from app.models.user import User
from app.services.file_service import FileService


def _user(*, id: int, role: UserRole) -> User:
    u = User(full_name="Test", username=f"u{id}", email=f"u{id}@x.com", hashed_password="x", role=role, is_active=True)
    u.id = id
    u.uuid = uuid_pkg.uuid4()
    return u


def _doctor(*, id: int, user: User) -> DoctorProfile:
    p = DoctorProfile(user_id=user.id, specialization="Cardiology", license_number=f"LIC-{id}")
    p.id = id
    return p


def _patient(*, id: int, user: User) -> PatientProfile:
    p = PatientProfile(user_id=user.id, date_of_birth=datetime.now(timezone.utc).date(), gender="male")
    p.id = id
    p.user = user
    return p


def _record(*, id: int, doctor_id: int, patient: PatientProfile) -> MedicalRecord:
    r = MedicalRecord(patient_id=patient.id, doctor_id=doctor_id, visit_date=datetime.now(timezone.utc))
    r.id = id
    r.uuid = uuid_pkg.uuid4()
    r.patient = patient
    return r


@pytest.fixture
def repos() -> dict[str, MagicMock]:
    mocks = {"files": MagicMock(), "records": MagicMock(), "doctors": MagicMock(), "appointments": MagicMock(), "storage": MagicMock()}

    def _fake_create(instance):
        instance.id = 999
        instance.uuid = uuid_pkg.uuid4()
        instance.created_at = datetime.now(timezone.utc)
        return instance

    mocks["files"].create.side_effect = _fake_create
    mocks["storage"].save.return_value = ("abc123.pdf", "deadbeef")
    return mocks


@pytest.fixture
def service(repos: dict[str, MagicMock]) -> FileService:
    return FileService(
        file_repository=repos["files"],
        medical_record_repository=repos["records"],
        doctor_repository=repos["doctors"],
        appointment_repository=repos["appointments"],
        storage=repos["storage"],
    )


class TestUpload:
    def test_uploads_without_a_medical_record_link(self, service, repos) -> None:
        user = _user(id=1, role=UserRole.patient)
        file = service.upload(content=b"data", original_filename="a.pdf", content_type="application/pdf", current_user=user)
        assert file.uploaded_by == user.id
        assert file.medical_record_id is None
        repos["files"].db.commit.assert_called_once()

    def test_authoring_doctor_can_attach_to_their_record(self, service, repos) -> None:
        doctor_user = _user(id=1, role=UserRole.doctor)
        doctor = _doctor(id=1, user=doctor_user)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        record = _record(id=1, doctor_id=1, patient=patient)
        repos["records"].get_by_uuid.return_value = record
        repos["doctors"].get_by_user_id.return_value = doctor

        file = service.upload(
            content=b"data", original_filename="a.pdf", content_type="application/pdf",
            current_user=doctor_user, medical_record_uuid=record.uuid,
        )
        assert file.medical_record_id == 1

    def test_non_authoring_doctor_cannot_attach(self, service, repos) -> None:
        doctor_user = _user(id=5, role=UserRole.doctor)
        patient = _patient(id=1, user=_user(id=2, role=UserRole.patient))
        record = _record(id=1, doctor_id=1, patient=patient)
        repos["records"].get_by_uuid.return_value = record
        repos["doctors"].get_by_user_id.return_value = _doctor(id=5, user=doctor_user)

        with pytest.raises(PermissionDeniedError):
            service.upload(
                content=b"data", original_filename="a.pdf", content_type="application/pdf",
                current_user=doctor_user, medical_record_uuid=record.uuid,
            )

    def test_unknown_record_raises_not_found(self, service, repos) -> None:
        repos["records"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.upload(
                content=b"data", original_filename="a.pdf", content_type="application/pdf",
                current_user=_user(id=1, role=UserRole.doctor), medical_record_uuid=uuid_pkg.uuid4(),
            )


class TestDownloadAuthorization:
    def test_uploader_can_download_their_own_file(self, service, repos) -> None:
        user = _user(id=1, role=UserRole.patient)
        f = MagicMock(uploaded_by=1, medical_record_id=None, storage_key="x.pdf")
        repos["files"].get_by_uuid.return_value = f
        repos["storage"].path_for.return_value = "/tmp/x.pdf"

        file, path = service.get_for_download(uuid_pkg.uuid4(), current_user=user)
        assert file is f

    def test_unrelated_user_cannot_download_unlinked_file(self, service, repos) -> None:
        f = MagicMock(uploaded_by=1, medical_record_id=None, storage_key="x.pdf")
        repos["files"].get_by_uuid.return_value = f

        with pytest.raises(PermissionDeniedError):
            service.get_for_download(uuid_pkg.uuid4(), current_user=_user(id=2, role=UserRole.patient))

    def test_raises_not_found_for_unknown_file(self, service, repos) -> None:
        repos["files"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.get_for_download(uuid_pkg.uuid4(), current_user=_user(id=1, role=UserRole.patient))
