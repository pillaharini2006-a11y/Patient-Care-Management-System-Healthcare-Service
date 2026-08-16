"""Integration tests for the /appointments endpoints (Module 11) over the
real HTTP stack — real middleware, routing, dependency resolution, and
exception handlers, with only the DB-touching repositories overridden (no
reachable PostgreSQL instance in this environment; see tests/conftest.py).

Covers the permission matrix that makes this router the authorization
bridge for every later clinical module: patient create/view/cancel-own,
doctor view-assigned/update-status/add-notes-own, admin view-all/
reschedule/cancel-any/assign-doctor — plus conflict detection (409) and
past-slot validation (422) over real HTTP status codes.
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.v1.deps import (
    get_appointment_repository,
    get_doctor_availability_repository,
    get_doctor_repository,
    get_notification_repository,
    get_patient_repository,
    get_user_repository,
)
from app.core.security import create_access_token
from app.main import app
from app.models.appointment import Appointment
from app.models.enums import AppointmentStatus, AppointmentType, BloodGroupType, GenderType, UserRole
from app.models.profile import DoctorProfile, PatientProfile
from app.models.user import User

_FUTURE = (datetime.now(timezone.utc) + timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)


def _make_user(*, id: int, role: UserRole, is_active: bool = True) -> User:
    user = User(
        full_name="Test User",
        username=f"user{id}",
        email=f"user{id}@example.com",
        hashed_password="irrelevant-for-this-test",
        role=role,
        is_active=is_active,
    )
    user.id = id
    user.uuid = uuid_pkg.uuid4()
    user.created_at = datetime.now(timezone.utc)
    return user


def _make_doctor(*, id: int, user: User) -> DoctorProfile:
    profile = DoctorProfile(user_id=user.id, specialization="Cardiology", license_number=f"LIC-{id}")
    profile.id = id
    profile.uuid = uuid_pkg.uuid4()
    profile.user = user
    return profile


def _make_patient(*, id: int, user: User) -> PatientProfile:
    profile = PatientProfile(
        user_id=user.id, date_of_birth=date(1990, 1, 1), gender=GenderType.other, blood_group=BloodGroupType.unknown
    )
    profile.id = id
    profile.uuid = uuid_pkg.uuid4()
    profile.user = user
    return profile


def _make_appointment(
    *, patient: PatientProfile, doctor: DoctorProfile, status: AppointmentStatus = AppointmentStatus.scheduled
) -> Appointment:
    appointment = Appointment(
        patient_id=patient.id,
        doctor_id=doctor.id,
        appointment_type=AppointmentType.regular,
        scheduled_at=_FUTURE,
        duration_minutes=30,
        status=status,
        reason="Checkup",
    )
    appointment.id = 1
    appointment.uuid = uuid_pkg.uuid4()
    appointment.created_at = datetime.now(timezone.utc)
    appointment.patient = patient
    appointment.doctor = doctor
    return appointment


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    app.dependency_overrides.clear()


def _authorize_as(
    role: UserRole,
    *,
    caller: User | None = None,
    appointment_repo: MagicMock | None = None,
    patient_repo: MagicMock | None = None,
    doctor_repo: MagicMock | None = None,
    availability_repo: MagicMock | None = None,
) -> tuple[dict[str, str], User]:
    caller = caller or _make_user(id=1, role=role)
    user_repo = MagicMock()
    user_repo.get_by_id.return_value = caller
    app.dependency_overrides[get_user_repository] = lambda: user_repo
    app.dependency_overrides[get_appointment_repository] = lambda: (appointment_repo or MagicMock())
    app.dependency_overrides[get_patient_repository] = lambda: (patient_repo or MagicMock())
    app.dependency_overrides[get_doctor_repository] = lambda: (doctor_repo or MagicMock())
    availability = availability_repo or MagicMock()
    availability.has_any_configured.return_value = False
    app.dependency_overrides[get_doctor_availability_repository] = lambda: availability
    # Module 17: AppointmentService optionally notifies on booking/cancellation.
    # Without this override, the real DB-backed NotificationRepository would
    # be resolved (get_notification_repository has no test-safe default),
    # breaking this suite's "no live DB touched" guarantee.
    app.dependency_overrides[get_notification_repository] = lambda: MagicMock()
    token = create_access_token(user_id=caller.id, role=role.value)
    return {"Authorization": f"Bearer {token}"}, caller


class TestBookingIsPatientOnly:
    def test_patient_can_book(self, client: TestClient) -> None:
        patient_user = _make_user(id=1, role=UserRole.patient)
        patient = _make_patient(id=1, user=patient_user)
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))

        patient_repo = MagicMock()
        patient_repo.get_by_user_id.return_value = patient
        doctor_repo = MagicMock()
        doctor_repo.get_by_uuid.return_value = doctor
        appointment_repo = MagicMock()
        appointment_repo.exists_overlapping.return_value = False

        def _fake_create(instance: object) -> object:
            instance.id = 5
            instance.uuid = uuid_pkg.uuid4()
            instance.created_at = datetime.now(timezone.utc)
            return instance

        appointment_repo.create.side_effect = _fake_create

        headers, _ = _authorize_as(
            UserRole.patient, caller=patient_user, appointment_repo=appointment_repo, patient_repo=patient_repo, doctor_repo=doctor_repo
        )

        response = client.post(
            "/api/v1/appointments",
            json={"doctor_id": str(doctor.uuid), "scheduled_at": _FUTURE.isoformat(), "duration_minutes": 30},
            headers=headers,
        )

        assert response.status_code == 201
        body = response.json()
        assert body["status"] == "scheduled"
        assert "consultation_notes" not in body

    def test_doctor_cannot_book(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.doctor)
        response = client.post(
            "/api/v1/appointments", json={"doctor_id": str(uuid_pkg.uuid4()), "scheduled_at": _FUTURE.isoformat()}, headers=headers
        )
        assert response.status_code == 403

    def test_admin_cannot_use_the_self_service_booking_route(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.admin)
        response = client.post(
            "/api/v1/appointments", json={"doctor_id": str(uuid_pkg.uuid4()), "scheduled_at": _FUTURE.isoformat()}, headers=headers
        )
        assert response.status_code == 403

    def test_rejects_booking_in_the_past(self, client: TestClient) -> None:
        patient_user = _make_user(id=1, role=UserRole.patient)
        patient = _make_patient(id=1, user=patient_user)
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))
        patient_repo = MagicMock()
        patient_repo.get_by_user_id.return_value = patient
        doctor_repo = MagicMock()
        doctor_repo.get_by_uuid.return_value = doctor

        headers, _ = _authorize_as(UserRole.patient, caller=patient_user, patient_repo=patient_repo, doctor_repo=doctor_repo)
        past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()

        response = client.post(
            "/api/v1/appointments", json={"doctor_id": str(doctor.uuid), "scheduled_at": past}, headers=headers
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_rejects_a_conflicting_slot_with_409(self, client: TestClient) -> None:
        patient_user = _make_user(id=1, role=UserRole.patient)
        patient = _make_patient(id=1, user=patient_user)
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))
        patient_repo = MagicMock()
        patient_repo.get_by_user_id.return_value = patient
        doctor_repo = MagicMock()
        doctor_repo.get_by_uuid.return_value = doctor
        appointment_repo = MagicMock()
        appointment_repo.exists_overlapping.return_value = True

        headers, _ = _authorize_as(
            UserRole.patient, caller=patient_user, appointment_repo=appointment_repo, patient_repo=patient_repo, doctor_repo=doctor_repo
        )

        response = client.post(
            "/api/v1/appointments",
            json={"doctor_id": str(doctor.uuid), "scheduled_at": _FUTURE.isoformat()},
            headers=headers,
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "CONFLICT"


class TestAdminBookingRouteIsAdminOnly:
    def test_admin_can_book_for_any_patient(self, client: TestClient) -> None:
        patient = _make_patient(id=1, user=_make_user(id=10, role=UserRole.patient))
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))
        patient_repo = MagicMock()
        patient_repo.get_by_uuid.return_value = patient
        doctor_repo = MagicMock()
        doctor_repo.get_by_uuid.return_value = doctor
        appointment_repo = MagicMock()
        appointment_repo.exists_overlapping.return_value = False

        def _fake_create(instance: object) -> object:
            instance.id = 5
            instance.uuid = uuid_pkg.uuid4()
            instance.created_at = datetime.now(timezone.utc)
            return instance

        appointment_repo.create.side_effect = _fake_create
        headers, _ = _authorize_as(UserRole.admin, appointment_repo=appointment_repo, patient_repo=patient_repo, doctor_repo=doctor_repo)

        response = client.post(
            "/api/v1/appointments/admin",
            json={"patient_id": str(patient.uuid), "doctor_id": str(doctor.uuid), "scheduled_at": _FUTURE.isoformat()},
            headers=headers,
        )
        assert response.status_code == 201
        assert "consultation_notes" in response.json()

    def test_patient_cannot_use_admin_booking_route(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.patient)
        response = client.post(
            "/api/v1/appointments/admin",
            json={"patient_id": str(uuid_pkg.uuid4()), "doctor_id": str(uuid_pkg.uuid4()), "scheduled_at": _FUTURE.isoformat()},
            headers=headers,
        )
        assert response.status_code == 403


class TestGetAppointmentIsRelationshipScoped:
    def test_owning_patient_can_view(self, client: TestClient) -> None:
        patient_user = _make_user(id=1, role=UserRole.patient)
        patient = _make_patient(id=1, user=patient_user)
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))
        appointment = _make_appointment(patient=patient, doctor=doctor)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment

        headers, _ = _authorize_as(UserRole.patient, caller=patient_user, appointment_repo=appointment_repo)
        response = client.get(f"/api/v1/appointments/{appointment.uuid}", headers=headers)

        assert response.status_code == 200
        assert "consultation_notes" not in response.json()

    def test_other_patient_gets_403(self, client: TestClient) -> None:
        other_patient_user = _make_user(id=2, role=UserRole.patient)
        patient = _make_patient(id=1, user=_make_user(id=1, role=UserRole.patient))
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))
        appointment = _make_appointment(patient=patient, doctor=doctor)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment

        headers, _ = _authorize_as(UserRole.patient, caller=other_patient_user, appointment_repo=appointment_repo)
        response = client.get(f"/api/v1/appointments/{appointment.uuid}", headers=headers)
        assert response.status_code == 403

    def test_assigned_doctor_can_view_with_notes(self, client: TestClient) -> None:
        doctor_user = _make_user(id=20, role=UserRole.doctor)
        patient = _make_patient(id=1, user=_make_user(id=1, role=UserRole.patient))
        doctor = _make_doctor(id=2, user=doctor_user)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment

        headers, _ = _authorize_as(UserRole.doctor, caller=doctor_user, appointment_repo=appointment_repo)
        response = client.get(f"/api/v1/appointments/{appointment.uuid}", headers=headers)

        assert response.status_code == 200
        assert "consultation_notes" in response.json()

    def test_admin_can_view_any(self, client: TestClient) -> None:
        patient = _make_patient(id=1, user=_make_user(id=1, role=UserRole.patient))
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))
        appointment = _make_appointment(patient=patient, doctor=doctor)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment

        headers, _ = _authorize_as(UserRole.admin, appointment_repo=appointment_repo)
        response = client.get(f"/api/v1/appointments/{appointment.uuid}", headers=headers)
        assert response.status_code == 200

    def test_unknown_uuid_is_404(self, client: TestClient) -> None:
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = None
        headers, _ = _authorize_as(UserRole.admin, appointment_repo=appointment_repo)
        response = client.get(f"/api/v1/appointments/{uuid_pkg.uuid4()}", headers=headers)
        assert response.status_code == 404


class TestCancelIsPatientOwnOrAdmin:
    def test_owning_patient_can_cancel(self, client: TestClient) -> None:
        patient_user = _make_user(id=1, role=UserRole.patient)
        patient = _make_patient(id=1, user=patient_user)
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))
        appointment = _make_appointment(patient=patient, doctor=doctor)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment

        headers, _ = _authorize_as(UserRole.patient, caller=patient_user, appointment_repo=appointment_repo)
        response = client.post(f"/api/v1/appointments/{appointment.uuid}/cancel", json={}, headers=headers)

        assert response.status_code == 200
        assert response.json()["status"] == "cancelled"

    def test_doctor_cannot_cancel(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.doctor)
        response = client.post(f"/api/v1/appointments/{uuid_pkg.uuid4()}/cancel", json={}, headers=headers)
        assert response.status_code == 403

    def test_admin_can_cancel_any(self, client: TestClient) -> None:
        patient = _make_patient(id=1, user=_make_user(id=1, role=UserRole.patient))
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))
        appointment = _make_appointment(patient=patient, doctor=doctor)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment

        headers, _ = _authorize_as(UserRole.admin, appointment_repo=appointment_repo)
        response = client.post(f"/api/v1/appointments/{appointment.uuid}/cancel", json={}, headers=headers)
        assert response.status_code == 200


class TestStatusUpdateIsDoctorOwnOnly:
    def test_assigned_doctor_can_update_status(self, client: TestClient) -> None:
        doctor_user = _make_user(id=20, role=UserRole.doctor)
        patient = _make_patient(id=1, user=_make_user(id=1, role=UserRole.patient))
        doctor = _make_doctor(id=2, user=doctor_user)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.scheduled)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment

        headers, _ = _authorize_as(UserRole.doctor, caller=doctor_user, appointment_repo=appointment_repo)
        response = client.patch(
            f"/api/v1/appointments/{appointment.uuid}/status", json={"status": "confirmed"}, headers=headers
        )
        assert response.status_code == 200
        assert response.json()["status"] == "confirmed"

    def test_other_doctor_gets_403(self, client: TestClient) -> None:
        other_doctor_user = _make_user(id=99, role=UserRole.doctor)
        patient = _make_patient(id=1, user=_make_user(id=1, role=UserRole.patient))
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.scheduled)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment

        headers, _ = _authorize_as(UserRole.doctor, caller=other_doctor_user, appointment_repo=appointment_repo)
        response = client.patch(
            f"/api/v1/appointments/{appointment.uuid}/status", json={"status": "confirmed"}, headers=headers
        )
        assert response.status_code == 403

    def test_patient_cannot_update_status(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.patient)
        response = client.patch(
            f"/api/v1/appointments/{uuid_pkg.uuid4()}/status", json={"status": "confirmed"}, headers=headers
        )
        assert response.status_code == 403

    def test_invalid_transition_is_409(self, client: TestClient) -> None:
        doctor_user = _make_user(id=20, role=UserRole.doctor)
        patient = _make_patient(id=1, user=_make_user(id=1, role=UserRole.patient))
        doctor = _make_doctor(id=2, user=doctor_user)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.completed)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment

        headers, _ = _authorize_as(UserRole.doctor, caller=doctor_user, appointment_repo=appointment_repo)
        response = client.patch(
            f"/api/v1/appointments/{appointment.uuid}/status", json={"status": "confirmed"}, headers=headers
        )
        assert response.status_code == 409


class TestConsultationNotesIsDoctorOwnOnly:
    def test_assigned_doctor_can_add_notes(self, client: TestClient) -> None:
        doctor_user = _make_user(id=20, role=UserRole.doctor)
        patient = _make_patient(id=1, user=_make_user(id=1, role=UserRole.patient))
        doctor = _make_doctor(id=2, user=doctor_user)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment

        headers, _ = _authorize_as(UserRole.doctor, caller=doctor_user, appointment_repo=appointment_repo)
        response = client.patch(
            f"/api/v1/appointments/{appointment.uuid}/notes", json={"consultation_notes": "Stable"}, headers=headers
        )
        assert response.status_code == 200
        assert response.json()["consultation_notes"] == "Stable"

    def test_patient_cannot_add_notes(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.patient)
        response = client.patch(
            f"/api/v1/appointments/{uuid_pkg.uuid4()}/notes", json={"consultation_notes": "x"}, headers=headers
        )
        assert response.status_code == 403


class TestRescheduleAndAssignDoctorAreAdminOnly:
    def test_admin_can_reschedule(self, client: TestClient) -> None:
        patient = _make_patient(id=1, user=_make_user(id=1, role=UserRole.patient))
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.confirmed)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment
        appointment_repo.exists_overlapping.return_value = False

        headers, _ = _authorize_as(UserRole.admin, appointment_repo=appointment_repo)
        new_time = _FUTURE + timedelta(days=1)
        response = client.patch(
            f"/api/v1/appointments/{appointment.uuid}/reschedule", json={"scheduled_at": new_time.isoformat()}, headers=headers
        )
        assert response.status_code == 200
        assert response.json()["status"] == "rescheduled"

    def test_doctor_cannot_reschedule(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.doctor)
        response = client.patch(
            f"/api/v1/appointments/{uuid_pkg.uuid4()}/reschedule",
            json={"scheduled_at": (_FUTURE + timedelta(days=1)).isoformat()},
            headers=headers,
        )
        assert response.status_code == 403

    def test_admin_can_assign_doctor(self, client: TestClient) -> None:
        patient = _make_patient(id=1, user=_make_user(id=1, role=UserRole.patient))
        doctor = _make_doctor(id=2, user=_make_user(id=20, role=UserRole.doctor))
        new_doctor = _make_doctor(id=5, user=_make_user(id=50, role=UserRole.doctor))
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.scheduled)
        appointment_repo = MagicMock()
        appointment_repo.get_by_uuid.return_value = appointment
        appointment_repo.exists_overlapping.return_value = False
        doctor_repo = MagicMock()
        doctor_repo.get_by_uuid.return_value = new_doctor

        headers, _ = _authorize_as(UserRole.admin, appointment_repo=appointment_repo, doctor_repo=doctor_repo)
        response = client.patch(
            f"/api/v1/appointments/{appointment.uuid}/assign-doctor", json={"doctor_id": str(new_doctor.uuid)}, headers=headers
        )
        assert response.status_code == 200

    def test_patient_cannot_assign_doctor(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.patient)
        response = client.patch(
            f"/api/v1/appointments/{uuid_pkg.uuid4()}/assign-doctor", json={"doctor_id": str(uuid_pkg.uuid4())}, headers=headers
        )
        assert response.status_code == 403


class TestListEndpointsAreRoleScoped:
    def test_patient_mine_returns_own_appointments(self, client: TestClient) -> None:
        patient_user = _make_user(id=1, role=UserRole.patient)
        patient = _make_patient(id=1, user=patient_user)
        patient_repo = MagicMock()
        patient_repo.get_by_user_id.return_value = patient
        appointment_repo = MagicMock()
        appointment_repo.list_by_patient.return_value = ([], 0)

        headers, _ = _authorize_as(UserRole.patient, caller=patient_user, patient_repo=patient_repo, appointment_repo=appointment_repo)
        response = client.get("/api/v1/appointments/mine", headers=headers)
        assert response.status_code == 200

    def test_doctor_cannot_hit_mine(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.doctor)
        response = client.get("/api/v1/appointments/mine", headers=headers)
        assert response.status_code == 403

    def test_doctor_assigned_returns_own_appointments(self, client: TestClient) -> None:
        doctor_user = _make_user(id=20, role=UserRole.doctor)
        doctor = _make_doctor(id=2, user=doctor_user)
        doctor_repo = MagicMock()
        doctor_repo.get_by_user_id.return_value = doctor
        appointment_repo = MagicMock()
        appointment_repo.list_by_doctor.return_value = ([], 0)

        headers, _ = _authorize_as(UserRole.doctor, caller=doctor_user, doctor_repo=doctor_repo, appointment_repo=appointment_repo)
        response = client.get("/api/v1/appointments/assigned", headers=headers)
        assert response.status_code == 200

    def test_patient_cannot_hit_assigned(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.patient)
        response = client.get("/api/v1/appointments/assigned", headers=headers)
        assert response.status_code == 403

    def test_admin_can_list_all(self, client: TestClient) -> None:
        appointment_repo = MagicMock()
        appointment_repo.list_all.return_value = ([], 0)
        headers, _ = _authorize_as(UserRole.admin, appointment_repo=appointment_repo)
        response = client.get("/api/v1/appointments", headers=headers)
        assert response.status_code == 200

    def test_doctor_cannot_list_all(self, client: TestClient) -> None:
        headers, _ = _authorize_as(UserRole.doctor)
        response = client.get("/api/v1/appointments", headers=headers)
        assert response.status_code == 403

    def test_unauthenticated_is_401(self, client: TestClient) -> None:
        response = client.get("/api/v1/appointments/mine")
        assert response.status_code == 401
