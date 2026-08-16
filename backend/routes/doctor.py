import os
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

import crud
from auth import require_role
from database import get_db
from models import Role, User
from schemas import (
    AppointmentOut,
    AppointmentStatusUpdate,
    MedicalRecordOut,
    PatientOut,
)

router = APIRouter(prefix="/doctor", tags=["doctor"])

doctor_only = require_role(Role.doctor)

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploads")


def _get_doctor_profile_or_404(db: Session, current_user: User):
    profile = crud.get_doctor_profile_by_user(db, current_user.id)
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found")
    return profile


@router.get("/appointments", response_model=list[AppointmentOut])
def get_my_appointments(db: Session = Depends(get_db), current_user: User = Depends(doctor_only)):
    profile = _get_doctor_profile_or_404(db, current_user)
    return crud.list_appointments_for_doctor(db, profile.id)


@router.put("/appointments/{appointment_id}/status", response_model=AppointmentOut)
def update_appointment_status(
    appointment_id: int,
    payload: AppointmentStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(doctor_only),
):
    profile = _get_doctor_profile_or_404(db, current_user)
    appointment = crud.get_appointment(db, appointment_id)
    if not appointment or appointment.doctor_id != profile.id:
        raise HTTPException(status_code=404, detail="Appointment not found")
    return crud.update_appointment_status(db, appointment_id, payload.status)


@router.get("/patients", response_model=list[PatientOut])
def get_my_patients(db: Session = Depends(get_db), current_user: User = Depends(doctor_only)):
    profile = _get_doctor_profile_or_404(db, current_user)
    appointments = crud.list_appointments_for_doctor(db, profile.id)
    patient_ids = {a.patient_id for a in appointments}
    return [crud.get_patient_profile(db, pid) for pid in patient_ids]


@router.post("/records", response_model=MedicalRecordOut, status_code=201)
async def create_record(
    patient_id: int = Form(...),
    diagnosis: str = Form(None),
    prescription: str = Form(None),
    notes: str = Form(None),
    file: UploadFile = File(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(doctor_only),
):
    profile = _get_doctor_profile_or_404(db, current_user)
    if not crud.get_patient_profile(db, patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")

    file_path = None
    if file is not None and file.filename:
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        ext = os.path.splitext(file.filename)[1]
        stored_name = f"{uuid.uuid4().hex}{ext}"
        stored_path = os.path.join(UPLOAD_DIR, stored_name)
        with open(stored_path, "wb") as f:
            f.write(await file.read())
        file_path = stored_name

    return crud.create_medical_record(
        db,
        patient_id=patient_id,
        doctor_id=profile.id,
        diagnosis=diagnosis,
        prescription=prescription,
        notes=notes,
        file_path=file_path,
    )


@router.get("/records/{patient_id}", response_model=list[MedicalRecordOut])
def get_patient_records(
    patient_id: int, db: Session = Depends(get_db), current_user: User = Depends(doctor_only)
):
    if not crud.get_patient_profile(db, patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    return crud.list_records_for_patient(db, patient_id)
