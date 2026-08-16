"""Unit tests for the AI Assistant tool set (Module 18) — no live LLM call,
just role-scoping and the error-envelope behavior of `app/ai/tools.py`."""

from __future__ import annotations

import json
import uuid as uuid_pkg
from unittest.mock import MagicMock

import pytest

from app.ai.tools import ToolServices, build_tools
from app.core.exceptions import NotFoundError
from app.models.enums import UserRole
from app.models.user import User


def _user(*, id: int, role: UserRole) -> User:
    u = User(full_name="Test", username=f"u{id}", email=f"u{id}@x.com", hashed_password="x", role=role, is_active=True)
    u.id = id
    u.uuid = uuid_pkg.uuid4()
    return u


@pytest.fixture
def services() -> ToolServices:
    return ToolServices(
        doctor_service=MagicMock(),
        appointment_service=MagicMock(),
        medical_record_service=MagicMock(),
        prescription_service=MagicMock(),
        health_metric_service=MagicMock(),
        analytics_service=MagicMock(),
    )


class TestRoleScoping:
    def test_patient_gets_the_patient_tool_set(self, services: ToolServices) -> None:
        tools = build_tools(current_user=_user(id=1, role=UserRole.patient), services=services)
        names = {t.name for t in tools}
        assert names == {
            "list_doctors",
            "get_appointment_stats",
            "list_my_appointments",
            "book_appointment",
            "list_my_prescriptions",
            "list_my_medical_records",
            "list_my_health_metrics",
            "get_my_health_summary",
        }

    def test_doctor_gets_the_doctor_tool_set(self, services: ToolServices) -> None:
        tools = build_tools(current_user=_user(id=1, role=UserRole.doctor), services=services)
        names = {t.name for t in tools}
        assert names == {"list_doctors", "get_appointment_stats", "list_assigned_appointments"}

    def test_admin_gets_the_admin_tool_set(self, services: ToolServices) -> None:
        tools = build_tools(current_user=_user(id=1, role=UserRole.admin), services=services)
        names = {t.name for t in tools}
        assert names == {"list_doctors", "get_appointment_stats", "get_analytics_summary"}

    def test_no_tool_accepts_a_user_id_or_patient_id_argument(self, services: ToolServices) -> None:
        """Identity injection rule (CHATBOT_TOOLS.md §1): no tool lets the
        caller specify *whose own data* to fetch (impersonation) — that's
        always server-side, via the closed-over `current_user`.

        `book_appointment.doctor_id` is deliberately exempt: it names the
        *target* of a booking (which doctor to see), not whose identity to
        act as — exactly like an admin's `patient_id` param elsewhere in
        the REST API when acting *on behalf of* a specific resource, never
        an impersonation vector. `current_user` itself must still never
        appear on any tool's schema, `book_appointment` included."""
        for role in (UserRole.patient, UserRole.doctor, UserRole.admin):
            tools = build_tools(current_user=_user(id=1, role=role), services=services)
            for tool in tools:
                schema_fields = set(tool.args_schema.model_fields.keys()) if tool.args_schema else set()
                assert "current_user" not in schema_fields
                assert "user_id" not in schema_fields
                if tool.name != "book_appointment":
                    assert not schema_fields & {"patient_id", "doctor_id"}


class TestErrorEnvelope:
    def test_domain_exception_becomes_an_ok_false_envelope(self, services: ToolServices) -> None:
        patient = _user(id=1, role=UserRole.patient)
        services.medical_record_service.list_my_records_as_patient.side_effect = NotFoundError("Patient profile not found")
        tools = build_tools(current_user=patient, services=services)
        tool = next(t for t in tools if t.name == "list_my_medical_records")

        raw = tool.func()
        payload = json.loads(raw)

        assert payload["ok"] is False
        assert payload["error"]["code"] == "NOT_FOUND"
        assert "Traceback" not in raw

    def test_successful_call_returns_ok_true_with_data(self, services: ToolServices) -> None:
        patient = _user(id=1, role=UserRole.patient)
        services.prescription_service.list_my_prescriptions.return_value = ([], 0)
        tools = build_tools(current_user=patient, services=services)
        tool = next(t for t in tools if t.name == "list_my_prescriptions")

        payload = json.loads(tool.func())
        assert payload["ok"] is True
        assert payload["data"]["total"] == 0

    def test_unexpected_exception_is_caught_too_not_just_apperror(self, services: ToolServices) -> None:
        """A DB error or bug inside a tool must never propagate raw out of
        `_envelope` — only `AppError` was caught before this redesign."""
        patient = _user(id=1, role=UserRole.patient)
        services.prescription_service.list_my_prescriptions.side_effect = RuntimeError("connection reset")
        tools = build_tools(current_user=patient, services=services)
        tool = next(t for t in tools if t.name == "list_my_prescriptions")

        raw = tool.func()
        payload = json.loads(raw)

        assert payload["ok"] is False
        assert payload["error"]["code"] == "TOOL_EXECUTION_ERROR"
        assert "connection reset" not in raw  # raw detail stays server-side (logs), never in the LLM-facing envelope


class TestListDoctors:
    def test_includes_id_for_booking_and_sorts_by_fee_desc(self, services: ToolServices) -> None:
        patient = _user(id=1, role=UserRole.patient)
        cheap = MagicMock(consultation_fee=50, years_of_experience=2)
        cheap.uuid = uuid_pkg.uuid4()
        cheap.user.full_name = "Dr. Cheap"
        cheap.specialization = "General"
        expensive = MagicMock(consultation_fee=500, years_of_experience=20)
        expensive.uuid = uuid_pkg.uuid4()
        expensive.user.full_name = "Dr. Expensive"
        expensive.specialization = "Surgery"
        services.doctor_service.list_doctors.return_value = ([cheap, expensive], 2)

        tools = build_tools(current_user=patient, services=services)
        tool = next(t for t in tools if t.name == "list_doctors")
        payload = json.loads(tool.func(sort_by="fee_desc", limit=1))

        assert payload["ok"] is True
        assert payload["data"]["items"][0]["name"] == "Dr. Expensive"
        assert payload["data"]["items"][0]["id"] == str(expensive.uuid)
        assert len(payload["data"]["items"]) == 1


class TestBookAppointment:
    def test_calls_book_for_self_with_a_parsed_payload(self, services: ToolServices) -> None:
        patient = _user(id=1, role=UserRole.patient)
        booked = MagicMock(status=MagicMock(value="scheduled"), reason="checkup")
        booked.uuid = uuid_pkg.uuid4()
        booked.doctor.user.full_name = "Dr. Dash"
        booked.scheduled_at.isoformat.return_value = "2026-08-01T10:00:00"
        services.appointment_service.book_for_self.return_value = booked
        doctor_uuid = uuid_pkg.uuid4()

        tools = build_tools(current_user=patient, services=services)
        tool = next(t for t in tools if t.name == "book_appointment")
        payload = json.loads(
            tool.func(doctor_id=str(doctor_uuid), scheduled_at="2026-08-01T10:00:00", reason="checkup")
        )

        assert payload["ok"] is True
        assert payload["data"]["doctor_name"] == "Dr. Dash"
        services.appointment_service.book_for_self.assert_called_once()
        call_kwargs = services.appointment_service.book_for_self.call_args.kwargs
        assert call_kwargs["current_user"] is patient
        sent_payload = services.appointment_service.book_for_self.call_args.args[0]
        assert sent_payload.doctor_id == doctor_uuid

    def test_domain_error_from_booking_is_enveloped_not_raised(self, services: ToolServices) -> None:
        from app.core.exceptions import ConflictError

        patient = _user(id=1, role=UserRole.patient)
        services.appointment_service.book_for_self.side_effect = ConflictError("Slot already taken")
        tools = build_tools(current_user=patient, services=services)
        tool = next(t for t in tools if t.name == "book_appointment")

        payload = json.loads(
            tool.func(doctor_id=str(uuid_pkg.uuid4()), scheduled_at="2026-08-01T10:00:00")
        )
        assert payload["ok"] is False
        assert payload["error"]["code"] == "CONFLICT"


class TestAppointmentStats:
    def test_delegates_to_the_auto_scoped_service_method(self, services: ToolServices) -> None:
        for role in (UserRole.patient, UserRole.doctor, UserRole.admin):
            services.appointment_service.get_appointment_stats.return_value = {"scheduled": 2, "completed": 5}
            user = _user(id=1, role=role)
            tools = build_tools(current_user=user, services=services)
            tool = next(t for t in tools if t.name == "get_appointment_stats")

            payload = json.loads(tool.func())
            assert payload["ok"] is True
            assert payload["data"] == {"scheduled": 2, "completed": 5}
            services.appointment_service.get_appointment_stats.assert_called_with(current_user=user)


class TestHealthSummary:
    def test_aggregates_all_four_sources_for_a_patient(self, services: ToolServices) -> None:
        patient = _user(id=1, role=UserRole.patient)
        services.health_metric_service.list_my_metrics.return_value = ([], 0)
        services.medical_record_service.list_my_records_as_patient.return_value = ([], 0)
        services.prescription_service.list_my_prescriptions.return_value = ([], 0)
        services.appointment_service.list_my_appointments_as_patient.return_value = ([], 0)

        tools = build_tools(current_user=patient, services=services)
        tool = next(t for t in tools if t.name == "get_my_health_summary")
        payload = json.loads(tool.func())

        assert payload["ok"] is True
        assert set(payload["data"].keys()) == {
            "recent_health_metrics",
            "recent_medical_records",
            "recent_prescriptions",
            "recent_appointments",
        }
        services.health_metric_service.list_my_metrics.assert_called_once()
        services.medical_record_service.list_my_records_as_patient.assert_called_once()
        services.prescription_service.list_my_prescriptions.assert_called_once()
        services.appointment_service.list_my_appointments_as_patient.assert_called_once()
