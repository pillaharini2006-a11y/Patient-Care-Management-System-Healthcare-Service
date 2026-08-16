from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import crud
from auth import require_role
from database import get_db
from models import Role, User
from schemas import (
    AppointmentCreate,
    AppointmentOut,
    DoctorOut,
    MedicalRecordOut,
    PatientOut,
    PatientProfileUpdate,
)

router = APIRouter(prefix="/patient", tags=["patient"])

patient_only = require_role(Role.patient)


def _get_patient_profile_or_404(db: Session, current_user: User):
    profile = crud.get_patient_profile_by_user(db, current_user.id)
    if not profile:
        raise HTTPException(status_code=404, detail="Patient profile not found")
    return profile


@router.get("/profile", response_model=PatientOut)
def get_my_profile(db: Session = Depends(get_db), current_user: User = Depends(patient_only)):
    return _get_patient_profile_or_404(db, current_user)


@router.put("/profile", response_model=PatientOut)
def update_my_profile(
    payload: PatientProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(patient_only),
):
    profile = _get_patient_profile_or_404(db, current_user)
    return crud.update_patient_profile(db, profile.id, payload.model_dump())


@router.get("/doctors", response_model=list[DoctorOut])
def list_available_doctors(db: Session = Depends(get_db), _patient: User = Depends(patient_only)):
    return crud.list_doctors(db)


@router.post("/appointments", response_model=AppointmentOut, status_code=201)
def book_appointment(
    payload: AppointmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(patient_only),
):
    profile = _get_patient_profile_or_404(db, current_user)
    if not crud.get_doctor_profile(db, payload.doctor_id):
        raise HTTPException(status_code=404, detail="Doctor not found")
    return crud.create_appointment(
        db,
        patient_id=profile.id,
        doctor_id=payload.doctor_id,
        appointment_date=payload.appointment_date,
        reason=payload.reason,
    )


@router.get("/appointments", response_model=list[AppointmentOut])
def get_my_appointments(db: Session = Depends(get_db), current_user: User = Depends(patient_only)):
    profile = _get_patient_profile_or_404(db, current_user)
    return crud.list_appointments_for_patient(db, profile.id)


@router.get("/records", response_model=list[MedicalRecordOut])
def get_my_records(db: Session = Depends(get_db), current_user: User = Depends(patient_only)):
    profile = _get_patient_profile_or_404(db, current_user)
    return crud.list_records_for_patient(db, profile.id)
