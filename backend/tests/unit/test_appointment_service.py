"""Unit tests for AppointmentService — repositories are mocked, no database required.

Verifies the Module 11 business rules: booking validation (past slots,
inactive accounts, availability windows, overlap conflicts), the
doctor-driven status state machine, patient/admin cancellation, and the
relationship-based ownership checks (`ensure_owner`) that make this module
the authorization bridge for every later clinical module
(docs/AUTHORIZATION_GUIDE.md §4).
"""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import date, datetime, time, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from app.models.appointment import Appointment
from app.models.enums import AppointmentStatus, AppointmentType, BloodGroupType, GenderType, UserRole
from app.models.profile import DoctorProfile, PatientProfile
from app.models.user import User
from app.schemas.appointment import (
    AdminAppointmentBookRequest,
    AppointmentAssignDoctorRequest,
    AppointmentBookRequest,
    AppointmentCancelRequest,
    AppointmentRescheduleRequest,
    AppointmentStatusUpdateRequest,
    ConsultationNotesUpdateRequest,
)
from app.services.appointment_service import AppointmentService

_FUTURE = datetime.now(timezone.utc) + timedelta(days=3)
_FUTURE = _FUTURE.replace(hour=10, minute=0, second=0, microsecond=0)
_PAST = datetime.now(timezone.utc) - timedelta(days=1)


def _make_user(*, id: int, role: UserRole, is_active: bool = True, full_name: str = "Test User") -> User:
    user = User(
        full_name=full_name,
        username=f"user{id}",
        email=f"user{id}@example.com",
        hashed_password="irrelevant-for-this-test",
        role=role,
        is_active=is_active,
    )
    user.id = id
    user.uuid = uuid_pkg.uuid4()
    return user


def _make_doctor(*, id: int, user_id: int, is_active: bool = True) -> DoctorProfile:
    user = _make_user(id=user_id, role=UserRole.doctor, is_active=is_active, full_name="Dr. Jane Doe")
    profile = DoctorProfile(
        user_id=user.id, specialization="Cardiology", license_number=f"LIC-{id}", years_of_experience=5
    )
    profile.id = id
    profile.uuid = uuid_pkg.uuid4()
    profile.user = user
    return profile


def _make_patient(*, id: int, user_id: int, is_active: bool = True) -> PatientProfile:
    user = _make_user(id=user_id, role=UserRole.patient, is_active=is_active, full_name="Patty Patient")
    profile = PatientProfile(
        user_id=user.id, date_of_birth=date(1990, 1, 1), gender=GenderType.other, blood_group=BloodGroupType.unknown
    )
    profile.id = id
    profile.uuid = uuid_pkg.uuid4()
    profile.user = user
    return profile


def _make_appointment(
    *, patient: PatientProfile, doctor: DoctorProfile, status: AppointmentStatus = AppointmentStatus.scheduled, **overrides
) -> Appointment:
    defaults: dict[str, object] = {
        "patient_id": patient.id,
        "doctor_id": doctor.id,
        "appointment_type": AppointmentType.regular,
        "scheduled_at": _FUTURE,
        "duration_minutes": 30,
        "status": status,
        "reason": "Checkup",
    }
    defaults.update(overrides)
    appointment = Appointment(**defaults)
    appointment.id = 1
    appointment.uuid = uuid_pkg.uuid4()
    appointment.created_at = datetime.now(timezone.utc)
    appointment.patient = patient
    appointment.doctor = doctor
    return appointment


@pytest.fixture
def repos() -> dict[str, MagicMock]:
    mocks = {"appointments": MagicMock(), "patients": MagicMock(), "doctors": MagicMock(), "availability": MagicMock()}

    def _fake_create(instance: object) -> object:
        if getattr(instance, "id", None) is None:
            instance.id = 999
        instance.uuid = uuid_pkg.uuid4()
        instance.created_at = datetime.now(timezone.utc)
        return instance

    mocks["appointments"].create.side_effect = _fake_create
    mocks["appointments"].exists_overlapping.return_value = False
    mocks["availability"].has_any_configured.return_value = False
    return mocks


@pytest.fixture
def service(repos: dict[str, MagicMock]) -> AppointmentService:
    return AppointmentService(
        appointment_repository=repos["appointments"],
        patient_repository=repos["patients"],
        doctor_repository=repos["doctors"],
        availability_repository=repos["availability"],
    )


class TestBookForSelf:
    def _payload(self, **overrides: object) -> AppointmentBookRequest:
        defaults = dict(doctor_id=uuid_pkg.uuid4(), scheduled_at=_FUTURE, duration_minutes=30, reason="Checkup")
        defaults.update(overrides)
        return AppointmentBookRequest(**defaults)

    def test_books_successfully_when_slot_is_free(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        repos["patients"].get_by_user_id.return_value = patient
        repos["doctors"].get_by_uuid.return_value = doctor

        appointment = service.book_for_self(self._payload(doctor_id=doctor.uuid), current_user=patient.user)

        assert appointment.status == AppointmentStatus.scheduled
        assert appointment.doctor_id == doctor.id
        assert appointment.patient_id == patient.id
        repos["appointments"].db.commit.assert_called_once()

    def test_raises_not_found_if_caller_has_no_patient_profile(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        repos["patients"].get_by_user_id.return_value = None
        with pytest.raises(NotFoundError):
            service.book_for_self(self._payload(), current_user=_make_user(id=1, role=UserRole.patient))

    def test_raises_not_found_for_unknown_doctor(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        repos["patients"].get_by_user_id.return_value = _make_patient(id=1, user_id=10)
        repos["doctors"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.book_for_self(self._payload(), current_user=_make_user(id=10, role=UserRole.patient))

    def test_rejects_a_slot_in_the_past(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        repos["patients"].get_by_user_id.return_value = patient
        repos["doctors"].get_by_uuid.return_value = doctor

        with pytest.raises(ValidationError):
            service.book_for_self(self._payload(doctor_id=doctor.uuid, scheduled_at=_PAST), current_user=patient.user)

    def test_rejects_an_inactive_doctor(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20, is_active=False)
        repos["patients"].get_by_user_id.return_value = patient
        repos["doctors"].get_by_uuid.return_value = doctor

        with pytest.raises(ValidationError):
            service.book_for_self(self._payload(doctor_id=doctor.uuid), current_user=patient.user)

    def test_rejects_a_conflicting_slot(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        repos["patients"].get_by_user_id.return_value = patient
        repos["doctors"].get_by_uuid.return_value = doctor
        repos["appointments"].exists_overlapping.return_value = True

        with pytest.raises(ConflictError):
            service.book_for_self(self._payload(doctor_id=doctor.uuid), current_user=patient.user)

    def test_rejects_a_slot_outside_configured_availability(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        repos["patients"].get_by_user_id.return_value = patient
        repos["doctors"].get_by_uuid.return_value = doctor
        repos["availability"].has_any_configured.return_value = True
        repos["availability"].list_active_for_day.return_value = []  # no window configured for this weekday

        with pytest.raises(ValidationError):
            service.book_for_self(self._payload(doctor_id=doctor.uuid), current_user=patient.user)

    def test_accepts_a_slot_inside_a_configured_window(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        repos["patients"].get_by_user_id.return_value = patient
        repos["doctors"].get_by_uuid.return_value = doctor
        repos["availability"].has_any_configured.return_value = True
        window = MagicMock(start_time=time(9, 0), end_time=time(17, 0))
        repos["availability"].list_active_for_day.return_value = [window]

        appointment = service.book_for_self(self._payload(doctor_id=doctor.uuid), current_user=patient.user)
        assert appointment.status == AppointmentStatus.scheduled


class TestBookForPatientAdmin:
    def test_rejects_an_inactive_patient(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10, is_active=False)
        doctor = _make_doctor(id=2, user_id=20)
        repos["patients"].get_by_uuid.return_value = patient
        repos["doctors"].get_by_uuid.return_value = doctor

        payload = AdminAppointmentBookRequest(patient_id=patient.uuid, doctor_id=doctor.uuid, scheduled_at=_FUTURE)
        with pytest.raises(ValidationError):
            service.book_for_patient(payload)

    def test_raises_not_found_for_unknown_patient(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        repos["patients"].get_by_uuid.return_value = None
        payload = AdminAppointmentBookRequest(patient_id=uuid_pkg.uuid4(), doctor_id=uuid_pkg.uuid4(), scheduled_at=_FUTURE)
        with pytest.raises(NotFoundError):
            service.book_for_patient(payload)


class TestGetAppointment:
    def test_owning_patient_can_view(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        repos["appointments"].get_by_uuid.return_value = appointment

        assert service.get_appointment(appointment.uuid, current_user=patient.user) is appointment

    def test_other_patient_is_denied(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        other_patient = _make_patient(id=3, user_id=30)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        repos["appointments"].get_by_uuid.return_value = appointment

        with pytest.raises(PermissionDeniedError):
            service.get_appointment(appointment.uuid, current_user=other_patient.user)

    def test_assigned_doctor_can_view(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        repos["appointments"].get_by_uuid.return_value = appointment

        assert service.get_appointment(appointment.uuid, current_user=doctor.user) is appointment

    def test_other_doctor_is_denied(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        other_doctor = _make_doctor(id=4, user_id=40)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        repos["appointments"].get_by_uuid.return_value = appointment

        with pytest.raises(PermissionDeniedError):
            service.get_appointment(appointment.uuid, current_user=other_doctor.user)

    def test_admin_can_view_any(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        repos["appointments"].get_by_uuid.return_value = appointment
        admin = _make_user(id=99, role=UserRole.admin)

        assert service.get_appointment(appointment.uuid, current_user=admin) is appointment

    def test_raises_not_found_for_unknown_uuid(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        repos["appointments"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.get_appointment(uuid_pkg.uuid4(), current_user=_make_user(id=1, role=UserRole.admin))


class TestCancel:
    def test_owning_patient_can_cancel(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        repos["appointments"].get_by_uuid.return_value = appointment

        result = service.cancel(appointment.uuid, AppointmentCancelRequest(cancellation_reason="Can't make it"), current_user=patient.user)

        assert result.status == AppointmentStatus.cancelled
        assert result.cancellation_reason == "Can't make it"

    def test_other_patient_cannot_cancel(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        other_patient = _make_patient(id=3, user_id=30)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        repos["appointments"].get_by_uuid.return_value = appointment

        with pytest.raises(PermissionDeniedError):
            service.cancel(appointment.uuid, AppointmentCancelRequest(), current_user=other_patient.user)

    def test_admin_can_cancel_any(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        repos["appointments"].get_by_uuid.return_value = appointment
        admin = _make_user(id=99, role=UserRole.admin)

        result = service.cancel(appointment.uuid, AppointmentCancelRequest(), current_user=admin)
        assert result.status == AppointmentStatus.cancelled

    def test_cannot_cancel_a_completed_appointment(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.completed)
        repos["appointments"].get_by_uuid.return_value = appointment

        with pytest.raises(ConflictError):
            service.cancel(appointment.uuid, AppointmentCancelRequest(), current_user=patient.user)


class TestUpdateStatus:
    def test_assigned_doctor_can_confirm_a_scheduled_appointment(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.scheduled)
        repos["appointments"].get_by_uuid.return_value = appointment

        result = service.update_status(
            appointment.uuid, AppointmentStatusUpdateRequest(status=AppointmentStatus.confirmed), current_user=doctor.user
        )
        assert result.status == AppointmentStatus.confirmed

    def test_other_doctor_cannot_update_status(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        other_doctor = _make_doctor(id=4, user_id=40)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        repos["appointments"].get_by_uuid.return_value = appointment

        with pytest.raises(PermissionDeniedError):
            service.update_status(
                appointment.uuid, AppointmentStatusUpdateRequest(status=AppointmentStatus.confirmed), current_user=other_doctor.user
            )

    def test_rejects_an_invalid_transition(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.scheduled)
        repos["appointments"].get_by_uuid.return_value = appointment

        with pytest.raises(ConflictError):
            service.update_status(
                appointment.uuid, AppointmentStatusUpdateRequest(status=AppointmentStatus.completed), current_user=doctor.user
            )

    def test_rejects_any_transition_from_a_terminal_status(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.completed)
        repos["appointments"].get_by_uuid.return_value = appointment

        with pytest.raises(ConflictError):
            service.update_status(
                appointment.uuid, AppointmentStatusUpdateRequest(status=AppointmentStatus.confirmed), current_user=doctor.user
            )

    def test_full_happy_path_workflow(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.scheduled)
        repos["appointments"].get_by_uuid.return_value = appointment

        for target in (AppointmentStatus.confirmed, AppointmentStatus.checked_in, AppointmentStatus.completed):
            appointment = service.update_status(
                appointment.uuid, AppointmentStatusUpdateRequest(status=target), current_user=doctor.user
            )
            assert appointment.status == target


class TestAddConsultationNotes:
    def test_assigned_doctor_can_add_notes(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        repos["appointments"].get_by_uuid.return_value = appointment

        result = service.add_consultation_notes(
            appointment.uuid, ConsultationNotesUpdateRequest(consultation_notes="BP normal"), current_user=doctor.user
        )
        assert result.consultation_notes == "BP normal"

    def test_other_doctor_cannot_add_notes(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        other_doctor = _make_doctor(id=4, user_id=40)
        appointment = _make_appointment(patient=patient, doctor=doctor)
        repos["appointments"].get_by_uuid.return_value = appointment

        with pytest.raises(PermissionDeniedError):
            service.add_consultation_notes(
                appointment.uuid, ConsultationNotesUpdateRequest(consultation_notes="x"), current_user=other_doctor.user
            )


class TestReschedule:
    def test_admin_can_reschedule(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.confirmed)
        repos["appointments"].get_by_uuid.return_value = appointment
        new_time = _FUTURE + timedelta(days=1)

        result = service.reschedule(appointment.uuid, AppointmentRescheduleRequest(scheduled_at=new_time))

        assert result.status == AppointmentStatus.rescheduled
        assert result.scheduled_at == new_time

    def test_rejects_rescheduling_a_terminal_appointment(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.cancelled)
        repos["appointments"].get_by_uuid.return_value = appointment

        with pytest.raises(ConflictError):
            service.reschedule(appointment.uuid, AppointmentRescheduleRequest(scheduled_at=_FUTURE + timedelta(days=1)))

    def test_rejects_a_conflicting_new_slot(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.scheduled)
        repos["appointments"].get_by_uuid.return_value = appointment
        repos["appointments"].exists_overlapping.return_value = True

        with pytest.raises(ConflictError):
            service.reschedule(appointment.uuid, AppointmentRescheduleRequest(scheduled_at=_FUTURE + timedelta(days=1)))


class TestAssignDoctor:
    def test_admin_can_reassign_doctor(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        new_doctor = _make_doctor(id=5, user_id=50)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.scheduled)
        repos["appointments"].get_by_uuid.return_value = appointment
        repos["doctors"].get_by_uuid.return_value = new_doctor

        result = service.assign_doctor(appointment.uuid, AppointmentAssignDoctorRequest(doctor_id=new_doctor.uuid))

        assert result.doctor_id == new_doctor.id

    def test_raises_not_found_for_unknown_new_doctor(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.scheduled)
        repos["appointments"].get_by_uuid.return_value = appointment
        repos["doctors"].get_by_uuid.return_value = None

        with pytest.raises(NotFoundError):
            service.assign_doctor(appointment.uuid, AppointmentAssignDoctorRequest(doctor_id=uuid_pkg.uuid4()))

    def test_rejects_reassigning_a_terminal_appointment(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        appointment = _make_appointment(patient=patient, doctor=doctor, status=AppointmentStatus.no_show)
        repos["appointments"].get_by_uuid.return_value = appointment

        with pytest.raises(ConflictError):
            service.assign_doctor(appointment.uuid, AppointmentAssignDoctorRequest(doctor_id=uuid_pkg.uuid4()))


class TestListMyAppointments:
    def test_patient_list_delegates_to_repository(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        repos["patients"].get_by_user_id.return_value = patient
        repos["appointments"].list_by_patient.return_value = ([], 0)

        result = service.list_my_appointments_as_patient(current_user=patient.user, status=None, limit=20, offset=0)

        assert result == ([], 0)
        repos["appointments"].list_by_patient.assert_called_once_with(patient_id=patient.id, status=None, limit=20, offset=0)

    def test_doctor_list_delegates_to_repository(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        doctor = _make_doctor(id=2, user_id=20)
        repos["doctors"].get_by_user_id.return_value = doctor
        repos["appointments"].list_by_doctor.return_value = ([], 0)

        result = service.list_my_appointments_as_doctor(current_user=doctor.user, status=None, limit=20, offset=0)

        assert result == ([], 0)
        repos["appointments"].list_by_doctor.assert_called_once_with(doctor_id=doctor.id, status=None, limit=20, offset=0)


class TestListAllAppointments:
    def test_raises_not_found_for_unknown_patient_filter(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        repos["patients"].get_by_uuid.return_value = None
        with pytest.raises(NotFoundError):
            service.list_all_appointments(patient_uuid=uuid_pkg.uuid4(), doctor_uuid=None, status=None, limit=20, offset=0)

    def test_resolves_uuid_filters_to_internal_ids(self, service: AppointmentService, repos: dict[str, MagicMock]) -> None:
        patient = _make_patient(id=1, user_id=10)
        doctor = _make_doctor(id=2, user_id=20)
        repos["patients"].get_by_uuid.return_value = patient
        repos["doctors"].get_by_uuid.return_value = doctor
        repos["appointments"].list_all.return_value = ([], 0)

        service.list_all_appointments(patient_uuid=patient.uuid, doctor_uuid=doctor.uuid, status=None, limit=20, offset=0)

        repos["appointments"].list_all.assert_called_once_with(
            patient_id=patient.id, doctor_id=doctor.id, status=None, limit=20, offset=0
        )


class TestGetAppointmentStats:
    """Module 20 revision: one method, auto-scoped by the caller's role —
    backs the AI Assistant's `get_appointment_stats` tool and any future
    REST use of the same aggregate."""

    def test_patient_gets_scoped_to_their_own_patient_id(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        patient_user = _make_user(id=1, role=UserRole.patient)
        patient = _make_patient(id=7, user_id=1)
        repos["patients"].get_by_user_id.return_value = patient
        repos["appointments"].count_by_status.return_value = {"scheduled": 2}

        result = service.get_appointment_stats(current_user=patient_user)

        assert result == {"scheduled": 2}
        repos["appointments"].count_by_status.assert_called_once_with(patient_id=7, doctor_id=None)

    def test_doctor_gets_scoped_to_their_own_doctor_id(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        doctor_user = _make_user(id=1, role=UserRole.doctor)
        doctor = _make_doctor(id=9, user_id=1)
        repos["doctors"].get_by_user_id.return_value = doctor
        repos["appointments"].count_by_status.return_value = {"completed": 4}

        result = service.get_appointment_stats(current_user=doctor_user)

        assert result == {"completed": 4}
        repos["appointments"].count_by_status.assert_called_once_with(patient_id=None, doctor_id=9)

    def test_admin_gets_clinic_wide_unscoped_counts(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        admin_user = _make_user(id=1, role=UserRole.admin)
        repos["appointments"].count_by_status.return_value = {"scheduled": 10, "completed": 40}

        result = service.get_appointment_stats(current_user=admin_user)

        assert result == {"scheduled": 10, "completed": 40}
        repos["appointments"].count_by_status.assert_called_once_with(patient_id=None, doctor_id=None)

    def test_patient_without_a_profile_raises_not_found(
        self, service: AppointmentService, repos: dict[str, MagicMock]
    ) -> None:
        repos["patients"].get_by_user_id.return_value = None
        with pytest.raises(NotFoundError):
            service.get_appointment_stats(current_user=_make_user(id=1, role=UserRole.patient))
