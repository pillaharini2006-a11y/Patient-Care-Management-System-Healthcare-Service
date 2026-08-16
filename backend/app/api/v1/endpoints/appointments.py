"""Appointment endpoints (BACKEND_ARCHITECTURE.md §2/§8, Module 11).

Per the Module 11 permission matrix: patients create/view/cancel their own
appointments; doctors view their assigned appointments, transition status,
and add consultation notes on their own appointments only; admins view
everything and may reschedule/cancel/reassign any appointment. Every route
that returns or mutates one specific appointment relies on
`AppointmentService`'s Layer 2 `ensure_owner` check — this router never
compares ids itself (docs/AUTHORIZATION_GUIDE.md).

Route order matters: `/mine` and `/assigned` are registered before
`/{appointment_uuid}` so they aren't swallowed by the UUID path parameter
(same reasoning as `doctors.py`'s `/me`).
"""

from __future__ import annotations

import uuid as uuid_pkg

from fastapi import APIRouter, Depends, status

from app.api.v1.deps import (
    get_appointment_service,
    get_current_user,
    require_admin,
    require_doctor,
    require_patient,
    require_role,
)
from app.models.enums import AppointmentStatus, UserRole
from app.models.user import User
from app.schemas.appointment import (
    AdminAppointmentBookRequest,
    AppointmentAssignDoctorRequest,
    AppointmentBookRequest,
    AppointmentCancelRequest,
    AppointmentOut,
    AppointmentPatientView,
    AppointmentRescheduleRequest,
    AppointmentStatusUpdateRequest,
    ConsultationNotesUpdateRequest,
)
from app.schemas.common import PaginatedResponse
from app.services.appointment_service import AppointmentService
from app.utils.pagination import PaginationParams, pagination_params

router = APIRouter(prefix="/appointments", tags=["appointments"])

_require_patient_or_admin = require_role(UserRole.patient, UserRole.admin)


@router.post("", response_model=AppointmentPatientView, status_code=status.HTTP_201_CREATED)
def book_appointment(
    payload: AppointmentBookRequest,
    current_user: User = Depends(require_patient),
    service: AppointmentService = Depends(get_appointment_service),
) -> AppointmentPatientView:
    """Book an appointment for the caller's own patient profile."""
    return AppointmentPatientView.from_model(service.book_for_self(payload, current_user=current_user))


@router.post(
    "/admin",
    response_model=AppointmentOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def book_appointment_for_patient(
    payload: AdminAppointmentBookRequest, service: AppointmentService = Depends(get_appointment_service)
) -> AppointmentOut:
    """Book an appointment on behalf of any patient (admin-only)."""
    return AppointmentOut.from_model(service.book_for_patient(payload))


@router.get("/mine", response_model=PaginatedResponse[AppointmentPatientView])
def list_my_appointments(
    appointment_status: AppointmentStatus | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_patient),
    service: AppointmentService = Depends(get_appointment_service),
) -> PaginatedResponse[AppointmentPatientView]:
    """List the caller's own appointments (patient-only)."""
    appointments, total = service.list_my_appointments_as_patient(
        current_user=current_user, status=appointment_status, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[AppointmentPatientView](
        items=[AppointmentPatientView.from_model(a) for a in appointments],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/assigned", response_model=PaginatedResponse[AppointmentOut])
def list_assigned_appointments(
    appointment_status: AppointmentStatus | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_doctor),
    service: AppointmentService = Depends(get_appointment_service),
) -> PaginatedResponse[AppointmentOut]:
    """List the caller's assigned appointments (doctor-only)."""
    appointments, total = service.list_my_appointments_as_doctor(
        current_user=current_user, status=appointment_status, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[AppointmentOut](
        items=[AppointmentOut.from_model(a) for a in appointments],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("", response_model=PaginatedResponse[AppointmentOut], dependencies=[Depends(require_admin)])
def list_all_appointments(
    patient_id: uuid_pkg.UUID | None = None,
    doctor_id: uuid_pkg.UUID | None = None,
    appointment_status: AppointmentStatus | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    service: AppointmentService = Depends(get_appointment_service),
) -> PaginatedResponse[AppointmentOut]:
    """List every appointment, optionally filtered by patient/doctor/status (admin-only)."""
    appointments, total = service.list_all_appointments(
        patient_uuid=patient_id,
        doctor_uuid=doctor_id,
        status=appointment_status,
        limit=pagination.limit,
        offset=pagination.offset,
    )
    return PaginatedResponse[AppointmentOut](
        items=[AppointmentOut.from_model(a) for a in appointments],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{appointment_uuid}")
def get_appointment(
    appointment_uuid: uuid_pkg.UUID,
    current_user: User = Depends(get_current_user),
    service: AppointmentService = Depends(get_appointment_service),
) -> AppointmentOut | AppointmentPatientView:
    """Fetch one appointment.

    Role-aware, same reasoning as `doctors.py`'s `get_doctor`: the service
    enforces *whether* the caller may see this appointment (relationship
    check); the router only picks *which* shape to render it in — the
    patient's own booking never includes `consultation_notes`.
    """
    appointment = service.get_appointment(appointment_uuid, current_user=current_user)
    if current_user.role == UserRole.patient:
        return AppointmentPatientView.from_model(appointment)
    return AppointmentOut.from_model(appointment)


@router.post("/{appointment_uuid}/cancel", dependencies=[Depends(_require_patient_or_admin)])
def cancel_appointment(
    appointment_uuid: uuid_pkg.UUID,
    payload: AppointmentCancelRequest,
    current_user: User = Depends(get_current_user),
    service: AppointmentService = Depends(get_appointment_service),
) -> AppointmentOut | AppointmentPatientView:
    """Cancel an appointment (the booking patient's own, or any as admin)."""
    appointment = service.cancel(appointment_uuid, payload, current_user=current_user)
    if current_user.role == UserRole.patient:
        return AppointmentPatientView.from_model(appointment)
    return AppointmentOut.from_model(appointment)


@router.patch("/{appointment_uuid}/status", response_model=AppointmentOut, dependencies=[Depends(require_doctor)])
def update_appointment_status(
    appointment_uuid: uuid_pkg.UUID,
    payload: AppointmentStatusUpdateRequest,
    current_user: User = Depends(require_doctor),
    service: AppointmentService = Depends(get_appointment_service),
) -> AppointmentOut:
    """Transition an appointment's status (the assigned doctor, own appointments only)."""
    return AppointmentOut.from_model(service.update_status(appointment_uuid, payload, current_user=current_user))


@router.patch("/{appointment_uuid}/notes", response_model=AppointmentOut, dependencies=[Depends(require_doctor)])
def update_consultation_notes(
    appointment_uuid: uuid_pkg.UUID,
    payload: ConsultationNotesUpdateRequest,
    current_user: User = Depends(require_doctor),
    service: AppointmentService = Depends(get_appointment_service),
) -> AppointmentOut:
    """Add/replace consultation notes (the assigned doctor, own appointments only)."""
    return AppointmentOut.from_model(
        service.add_consultation_notes(appointment_uuid, payload, current_user=current_user)
    )


@router.patch(
    "/{appointment_uuid}/reschedule", response_model=AppointmentOut, dependencies=[Depends(require_admin)]
)
def reschedule_appointment(
    appointment_uuid: uuid_pkg.UUID,
    payload: AppointmentRescheduleRequest,
    service: AppointmentService = Depends(get_appointment_service),
) -> AppointmentOut:
    """Move an appointment to a new time (admin-only)."""
    return AppointmentOut.from_model(service.reschedule(appointment_uuid, payload))


@router.patch(
    "/{appointment_uuid}/assign-doctor", response_model=AppointmentOut, dependencies=[Depends(require_admin)]
)
def assign_doctor(
    appointment_uuid: uuid_pkg.UUID,
    payload: AppointmentAssignDoctorRequest,
    service: AppointmentService = Depends(get_appointment_service),
) -> AppointmentOut:
    """Reassign an appointment to a different doctor, same time slot (admin-only)."""
    return AppointmentOut.from_model(service.assign_doctor(appointment_uuid, payload))
