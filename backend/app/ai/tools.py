"""Role-scoped LangChain tools for the AI Assistant (Module 18, revised).

Hard rule (AI_ASSISTANT_ARCHITECTURE.md, ARCHITECTURE.md §7): **the LLM
never generates SQL and never touches the database directly.** Every tool
here is a thin wrapper around an existing service-layer method — the same
services the REST API uses — so authorization and business rules are
defined exactly once and can never drift between the chat and REST entry
points (docs/CHATBOT_TOOLS.md §0/§1).

Identity injection: `current_user` is captured in a closure at tool-build
time from the verified JWT-derived session, never accepted as a tool
argument — a prompt-injected message can never make a tool act as a
different user (docs/CHATBOT_TOOLS.md §1's "Identity injection" rule).

Read tools *and* one write tool (`book_appointment`) are registered here.
`book_appointment` calls the exact same `AppointmentService.book_for_self`
the REST booking endpoint uses — it never inserts a row itself — and the
system prompt (`app/ai/prompts.py`) requires the LLM to restate and get
explicit user confirmation before calling it (docs/CHATBOT_TOOLS.md §1's
"Read vs. write tools" rule). This is a prompt-level confirmation gate,
not a hard, code-enforced multi-turn state machine — a stronger
code-level gate (idempotency keys, a dedicated "pending confirmation"
state) remains a documented future improvement, not silently pretended
to already exist.

Every tool call is logged at start and end (`ai_tool_start`/`ai_tool_end`)
with duration and row count, regardless of outcome — structured-log audit
trail per docs/CHATBOT_TOOLS.md §1's "Audit logging" rule. Every tool
returns the same envelope shape (`{"ok": true, "data": ...}` /
`{"ok": false, "error": {...}}`), serialized as JSON text, so the LLM
never sees a raw Python stack trace on failure — this now catches *any*
unexpected exception (e.g. a database error mid-tool-call), not only the
service layer's own domain exceptions, so a DB hiccup during one tool
call degrades to a clean envelope instead of aborting the whole
conversation turn (see `chat_service.py` for how a *provider-level*
failure, as opposed to a single tool's failure, is handled).
"""

from __future__ import annotations

import json
import time
import uuid as uuid_pkg
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.models.enums import AppointmentType, MetricType, UserRole
from app.models.user import User
from app.schemas.appointment import AppointmentBookRequest
from app.services.analytics_service import AnalyticsService
from app.services.appointment_service import AppointmentService
from app.services.doctor_service import DoctorService
from app.services.health_metric_service import HealthMetricService
from app.services.medical_record_service import MedicalRecordService
from app.services.prescription_service import PrescriptionService

logger = get_logger(__name__)


@dataclass
class ToolServices:
    """Bag of already-constructed, request-scoped services a tool set may draw from.

    A plain dataclass, not a Pydantic model — this is an internal DI
    container passed only between Python code (never serialized, never
    crossing an API boundary), so Pydantic's runtime `isinstance`
    validation would only add overhead and friction for tests that
    reasonably pass mocked services in.
    """

    doctor_service: DoctorService
    appointment_service: AppointmentService
    medical_record_service: MedicalRecordService
    prescription_service: PrescriptionService
    health_metric_service: HealthMetricService
    analytics_service: AnalyticsService


def _row_count(data: Any) -> int:
    """Best-effort row count for the `rows_returned` log field.

    List-shaped tool payloads use `{"total": ..., "items": [...]}`
    (every `list_*` tool below) — count `items`. Everything else (a
    booking result, a health summary, a stats dict) is one logical
    result, or zero if the tool legitimately returned nothing.
    """
    if isinstance(data, dict):
        items = data.get("items")
        if isinstance(items, list):
            return len(items)
        return 1 if data else 0
    if isinstance(data, list):
        return len(data)
    return 1 if data is not None else 0


def _envelope(fn: Callable[[], Any], *, tool_name: str, current_user: User) -> str:
    """Run a tool body, translate exceptions into the shared envelope, log, and serialize.

    Catches `AppError` (expected domain failures — not found, permission
    denied, validation, conflict) *and* any other `Exception` (unexpected
    failures — a DB error, a bug) so neither ever propagates out of a tool
    call as a raw traceback the LLM would otherwise see verbatim. The two
    cases are logged and coded differently so server-side logs can still
    tell them apart even though the LLM-facing envelope shape is the same.
    """
    started = time.monotonic()
    logger.info("ai_tool_start", tool_name=tool_name, user_id=current_user.id, role=current_user.role.value)
    try:
        data = fn()
        result: dict[str, Any] = {"ok": True, "data": data}
        duration_ms = round((time.monotonic() - started) * 1000, 2)
        logger.info(
            "ai_tool_end",
            tool_name=tool_name,
            user_id=current_user.id,
            role=current_user.role.value,
            ok=True,
            duration_ms=duration_ms,
            rows_returned=_row_count(data),
        )
    except AppError as exc:
        result = {"ok": False, "error": {"code": exc.code, "message": exc.message}}
        duration_ms = round((time.monotonic() - started) * 1000, 2)
        logger.warning(
            "ai_tool_end",
            tool_name=tool_name,
            user_id=current_user.id,
            role=current_user.role.value,
            ok=False,
            duration_ms=duration_ms,
            error_code=exc.code,
            error_message=exc.message,
        )
    except Exception as exc:  # unexpected: DB errors, bugs — never leak raw to the LLM
        result = {"ok": False, "error": {"code": "TOOL_EXECUTION_ERROR", "message": "This tool failed unexpectedly."}}
        duration_ms = round((time.monotonic() - started) * 1000, 2)
        logger.error(
            "ai_tool_end",
            tool_name=tool_name,
            user_id=current_user.id,
            role=current_user.role.value,
            ok=False,
            duration_ms=duration_ms,
            error_code="TOOL_EXECUTION_ERROR",
            error_detail=str(exc),
            exc_info=True,
        )
    return json.dumps(result, default=str)


class _NoArgs(BaseModel):
    pass


class ListDoctorsArgs(BaseModel):
    specialization: str | None = Field(default=None, description="Filter by medical specialty, e.g. 'Cardiology'")
    search: str | None = Field(default=None, description="Free-text search over doctor name/specialization")
    sort_by: Literal["fee_desc", "fee_asc", "experience_desc", "experience_asc"] | None = Field(
        default=None,
        description=(
            "Sort order. Use 'fee_desc' for 'highest fee'/'most expensive' questions, 'fee_asc' for "
            "'cheapest'/'lowest fee', 'experience_desc' for 'most experienced', 'experience_asc' for "
            "'least experienced'. Leave unset for a plain unsorted directory listing."
        ),
    )
    limit: int = Field(default=20, ge=1, le=50, description="Max doctors to return. Use a small number (e.g. 3) for 'top N' questions.")


class ListAppointmentsArgs(BaseModel):
    status: str | None = Field(
        default=None,
        description="Filter by exact appointment status: 'scheduled', 'confirmed', 'checked_in', 'completed', 'cancelled', 'no_show', or 'rescheduled'. 'scheduled' is the initial/pending/awaiting-confirmation state. Leave unset to list every status.",
    )


class ListHealthMetricsArgs(BaseModel):
    metric_type: str | None = Field(default=None, description="Filter by vital type, e.g. 'heart_rate', 'weight'")


class BookAppointmentArgs(BaseModel):
    doctor_id: str = Field(description="The doctor's `id` field as returned by the list_doctors tool — always look the doctor up first if you don't already have this from earlier in the conversation.")
    scheduled_at: str = Field(description="Appointment date/time as an ISO-8601 string, e.g. '2026-08-01T14:30:00'. Must be in the future.")
    duration_minutes: int = Field(default=30, ge=5, le=180, description="Appointment length in minutes.")
    appointment_type: Literal["regular", "follow_up"] = Field(default="regular")
    reason: str | None = Field(default=None, max_length=500, description="Brief reason for the visit, if the user gave one.")


def build_tools(*, current_user: User, services: ToolServices) -> list[StructuredTool]:
    """Build the tool list available to this user, filtered by role.

    Args:
        current_user: The authenticated caller — captured by closure, never
            a tool argument.
        services: Request-scoped service instances the tools call into.

    Returns:
        The `StructuredTool` list to bind to the LLM for this conversation.
    """
    tools: list[StructuredTool] = []

    def list_doctors(
        specialization: str | None = None, search: str | None = None, sort_by: str | None = None, limit: int = 20
    ) -> str:
        def _run() -> Any:
            # Sorting/top-N happens here, in Python, over an already-authorized
            # result the service returned — never as an LLM-authored ORDER BY.
            # The backing page is fetched larger than `limit` so a sort is
            # correct across the full doctor directory, not just its first
            # unsorted page; the doctor directory is small enough (see
            # DoctorRepository) that this is cheap.
            items, total = services.doctor_service.list_doctors(
                specialization=specialization, search=search, limit=100, offset=0
            )
            rows = [
                {
                    "id": str(d.uuid),
                    "name": d.user.full_name,
                    "specialization": d.specialization,
                    "years_of_experience": d.years_of_experience,
                    "consultation_fee": float(d.consultation_fee) if d.consultation_fee is not None else None,
                }
                for d in items
            ]
            if sort_by == "fee_desc":
                rows.sort(key=lambda r: (r["consultation_fee"] is None, -(r["consultation_fee"] or 0)))
            elif sort_by == "fee_asc":
                rows.sort(key=lambda r: (r["consultation_fee"] is None, r["consultation_fee"] or 0))
            elif sort_by == "experience_desc":
                rows.sort(key=lambda r: (r["years_of_experience"] is None, -(r["years_of_experience"] or 0)))
            elif sort_by == "experience_asc":
                rows.sort(key=lambda r: (r["years_of_experience"] is None, r["years_of_experience"] or 0))
            return {"total": total, "items": rows[:limit]}

        return _envelope(_run, tool_name="list_doctors", current_user=current_user)

    tools.append(
        StructuredTool.from_function(
            func=list_doctors,
            name="list_doctors",
            description=(
                "Browse, search, or rank the hospital's doctor directory. Any user may call this. "
                "Covers questions phrased as: 'list the doctors', 'show all doctors', 'doctor list', "
                "'available doctors', 'which doctor is taking the highest fee', 'top 3 highest "
                "consultation fees', 'highest paid doctor', 'most expensive doctor', 'cheapest doctor', "
                "'most experienced doctor'. For ranking questions, set `sort_by` and a small `limit` "
                "instead of asking for everything and sorting yourself — the tool returns pre-sorted, "
                "authoritative results. Each returned doctor's `id` is required to book an appointment "
                "with them via book_appointment."
            ),
            args_schema=ListDoctorsArgs,
        )
    )

    def get_appointment_stats() -> str:
        def _run() -> Any:
            return services.appointment_service.get_appointment_stats(current_user=current_user)

        return _envelope(_run, tool_name="get_appointment_stats", current_user=current_user)

    tools.append(
        StructuredTool.from_function(
            func=get_appointment_stats,
            name="get_appointment_stats",
            description=(
                "Count the caller's own appointments broken down by status. Automatically scoped: a "
                "patient gets only their own counts, a doctor gets only their own, an admin gets the "
                "whole clinic's counts. Covers questions phrased as: 'how many appointments are "
                "completed', 'completed appointments', 'completed consultations', 'finished "
                "appointments', 'how many pending appointments', 'pending consultations', 'appointments "
                "waiting', 'upcoming appointments count'. The returned keys are the real status values: "
                "'scheduled' (the initial/pending/awaiting-confirmation state — use this count when the "
                "user says 'pending'), 'confirmed', 'checked_in', 'completed', 'cancelled', 'no_show', "
                "'rescheduled'."
            ),
            args_schema=_NoArgs,
        )
    )

    if current_user.role == UserRole.patient:

        def list_my_appointments(status: str | None = None) -> str:
            def _run() -> Any:
                from app.models.enums import AppointmentStatus

                status_enum = AppointmentStatus(status) if status else None
                items, total = services.appointment_service.list_my_appointments_as_patient(
                    current_user=current_user, status=status_enum, limit=20, offset=0
                )
                return {
                    "total": total,
                    "items": [
                        {
                            "id": str(a.uuid),
                            "doctor_name": a.doctor.user.full_name,
                            "scheduled_at": a.scheduled_at.isoformat(),
                            "status": a.status.value,
                            "reason": a.reason,
                        }
                        for a in items
                    ],
                }

            return _envelope(_run, tool_name="list_my_appointments", current_user=current_user)

        tools.append(
            StructuredTool.from_function(
                func=list_my_appointments,
                name="list_my_appointments",
                description=(
                    "List the caller's own appointments, optionally filtered by status. Covers questions "
                    "phrased as: 'show upcoming appointments', 'my appointments', 'next appointment', "
                    "'appointment history', 'do I have any appointments'. Results are newest-scheduled-"
                    "first — for 'next appointment', look at the entries with a future `scheduled_at` and "
                    "a non-terminal status ('scheduled', 'confirmed', 'checked_in') and pick the soonest."
                ),
                args_schema=ListAppointmentsArgs,
            )
        )

        def book_appointment(
            doctor_id: str,
            scheduled_at: str,
            duration_minutes: int = 30,
            appointment_type: str = "regular",
            reason: str | None = None,
        ) -> str:
            def _run() -> Any:
                payload = AppointmentBookRequest(
                    doctor_id=uuid_pkg.UUID(doctor_id),
                    scheduled_at=datetime.fromisoformat(scheduled_at),
                    duration_minutes=duration_minutes,
                    appointment_type=AppointmentType(appointment_type),
                    reason=reason,
                )
                appointment = services.appointment_service.book_for_self(payload, current_user=current_user)
                return {
                    "id": str(appointment.uuid),
                    "doctor_name": appointment.doctor.user.full_name,
                    "scheduled_at": appointment.scheduled_at.isoformat(),
                    "status": appointment.status.value,
                    "reason": appointment.reason,
                }

            return _envelope(_run, tool_name="book_appointment", current_user=current_user)

        tools.append(
            StructuredTool.from_function(
                func=book_appointment,
                name="book_appointment",
                description=(
                    "Book a new appointment for the caller with a specific doctor, using the real "
                    "booking workflow (validates the slot, checks doctor availability/conflicts — never "
                    "a direct database write). Covers requests phrased as: 'create appointment', 'book "
                    "appointment', 'schedule appointment', 'I want to see a doctor', 'book me with Dr. "
                    "X'. REQUIRED before calling: (1) resolve the doctor's `id` via list_doctors if you "
                    "don't already have it, (2) restate the doctor's name, date, time, and reason back to "
                    "the user in a message and get their explicit confirmation ('yes'/'confirm'/similar) "
                    "in their own next message — never call this tool in the same turn you first proposed "
                    "the booking."
                ),
                args_schema=BookAppointmentArgs,
            )
        )

        def list_my_prescriptions() -> str:
            def _run() -> Any:
                items, total = services.prescription_service.list_my_prescriptions(current_user=current_user, limit=20, offset=0)
                return {
                    "total": total,
                    "items": [
                        {
                            "prescribed_date": p.prescribed_date.isoformat(),
                            "doctor_name": p.doctor.user.full_name,
                            "medicines": [f"{i.medicine_name} {i.dosage} {i.frequency}" for i in p.items],
                        }
                        for p in items
                    ],
                }

            return _envelope(_run, tool_name="list_my_prescriptions", current_user=current_user)

        tools.append(
            StructuredTool.from_function(
                func=list_my_prescriptions,
                name="list_my_prescriptions",
                description=(
                    "List the caller's own current and past prescriptions, including medicine name/dosage/frequency. "
                    "Covers questions phrased as: 'show prescriptions', 'my prescriptions', 'prescribed medicines', 'medications', 'pills'."
                ),
                args_schema=_NoArgs,
            )
        )

        def list_my_medical_records() -> str:
            def _run() -> Any:
                items, total = services.medical_record_service.list_my_records_as_patient(current_user=current_user, limit=20, offset=0)
                return {
                    "total": total,
                    "items": [
                        {
                            "visit_date": r.visit_date.isoformat(),
                            "doctor_name": r.doctor.user.full_name,
                            "chief_complaint": r.chief_complaint,
                            "diagnoses": [d.diagnosis_name for d in r.diagnoses],
                        }
                        for r in items
                    ],
                }

            return _envelope(_run, tool_name="list_my_medical_records", current_user=current_user)

        tools.append(
            StructuredTool.from_function(
                func=list_my_medical_records,
                name="list_my_medical_records",
                description=(
                    "List the caller's own medical record history: past visits, chief complaints, and diagnoses. "
                    "Covers questions phrased as: 'show medical records', 'my medical records', 'past visit history', 'diagnoses'."
                ),
                args_schema=_NoArgs,
            )
        )

        def list_my_health_metrics(metric_type: str | None = None) -> str:
            def _run() -> Any:
                metric_enum = MetricType(metric_type) if metric_type else None
                items, total = services.health_metric_service.list_my_metrics(
                    current_user=current_user, metric_type=metric_enum, limit=20, offset=0
                )
                return {
                    "total": total,
                    "items": [
                        {"metric_type": m.metric_type.value, "value": float(m.value), "unit": m.unit, "recorded_at": m.recorded_at.isoformat()}
                        for m in items
                    ],
                }

            return _envelope(_run, tool_name="list_my_health_metrics", current_user=current_user)

        tools.append(
            StructuredTool.from_function(
                func=list_my_health_metrics,
                name="list_my_health_metrics",
                description=(
                    "List the caller's own recorded vitals/health metrics (heart rate, weight, blood pressure, etc.), optionally filtered by type. "
                    "Covers questions phrased as: 'show my vitals', 'my health metrics', 'heart rate', 'blood pressure', 'weight history'."
                ),
                args_schema=ListHealthMetricsArgs,
            )
        )

        def get_my_health_summary() -> str:
            def _run() -> Any:
                metrics, _ = services.health_metric_service.list_my_metrics(
                    current_user=current_user, metric_type=None, limit=5, offset=0
                )
                records, _ = services.medical_record_service.list_my_records_as_patient(current_user=current_user, limit=3, offset=0)
                prescriptions, _ = services.prescription_service.list_my_prescriptions(current_user=current_user, limit=5, offset=0)
                appointments, _ = services.appointment_service.list_my_appointments_as_patient(
                    current_user=current_user, status=None, limit=5, offset=0
                )
                return {
                    "recent_health_metrics": [
                        {"metric_type": m.metric_type.value, "value": float(m.value), "unit": m.unit, "recorded_at": m.recorded_at.isoformat()}
                        for m in metrics
                    ],
                    "recent_medical_records": [
                        {
                            "visit_date": r.visit_date.isoformat(),
                            "doctor_name": r.doctor.user.full_name,
                            "chief_complaint": r.chief_complaint,
                            "diagnoses": [d.diagnosis_name for d in r.diagnoses],
                        }
                        for r in records
                    ],
                    "recent_prescriptions": [
                        {
                            "prescribed_date": p.prescribed_date.isoformat(),
                            "doctor_name": p.doctor.user.full_name,
                            "medicines": [f"{i.medicine_name} {i.dosage} {i.frequency}" for i in p.items],
                        }
                        for p in prescriptions
                    ],
                    "recent_appointments": [
                        {"doctor_name": a.doctor.user.full_name, "scheduled_at": a.scheduled_at.isoformat(), "status": a.status.value}
                        for a in appointments
                    ],
                }

            return _envelope(_run, tool_name="get_my_health_summary", current_user=current_user)

        tools.append(
            StructuredTool.from_function(
                func=get_my_health_summary,
                name="get_my_health_summary",
                description=(
                    "Get one combined snapshot of the caller's own recent health data: latest vitals/"
                    "health metrics, recent medical records (with diagnoses), recent prescriptions, and "
                    "recent appointments. Covers questions phrased as: 'what is my health condition', "
                    "'show my health summary', 'my latest health report', 'how am I doing'. Prefer this "
                    "over calling each list_my_* tool separately when the question is broad/open-ended "
                    "rather than about one specific thing."
                ),
                args_schema=_NoArgs,
            )
        )

    if current_user.role == UserRole.doctor:

        def list_assigned_appointments(status: str | None = None) -> str:
            def _run() -> Any:
                from app.models.enums import AppointmentStatus

                status_enum = AppointmentStatus(status) if status else None
                items, total = services.appointment_service.list_my_appointments_as_doctor(
                    current_user=current_user, status=status_enum, limit=20, offset=0
                )
                return {
                    "total": total,
                    "items": [
                        {
                            "id": str(a.uuid),
                            "patient_name": a.patient.user.full_name,
                            "scheduled_at": a.scheduled_at.isoformat(),
                            "status": a.status.value,
                        }
                        for a in items
                    ],
                }

            return _envelope(_run, tool_name="list_assigned_appointments", current_user=current_user)

        tools.append(
            StructuredTool.from_function(
                func=list_assigned_appointments,
                name="list_assigned_appointments",
                description=(
                    "List the caller's own assigned appointments as a doctor, optionally filtered by "
                    "status. Covers questions phrased as: 'my appointments', 'my schedule', 'upcoming "
                    "appointments', 'appointment history', 'today's appointments' (filter results to "
                    "today's date client-side after calling this)."
                ),
                args_schema=ListAppointmentsArgs,
            )
        )

    if current_user.role == UserRole.admin:

        def get_analytics_summary() -> str:
            def _run() -> Any:
                summary = services.analytics_service.get_summary(days=30)
                return summary.model_dump(mode="json")

            return _envelope(_run, tool_name="get_analytics_summary", current_user=current_user)

        tools.append(
            StructuredTool.from_function(
                func=get_analytics_summary,
                name="get_analytics_summary",
                description=(
                    "Get a 30-day platform analytics summary: appointment volume/status breakdown, "
                    "patient demographics (gender, blood group), and doctor specialization breakdown. "
                    "Covers broad operational questions about the whole clinic over the last month. For "
                    "a live, current appointment-status breakdown (not a 30-day window), prefer "
                    "get_appointment_stats instead."
                ),
                args_schema=_NoArgs,
            )
        )

    return tools
