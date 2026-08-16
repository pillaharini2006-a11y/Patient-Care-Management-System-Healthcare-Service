from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import crud
from auth import require_role
from database import get_db
from models import Role
from schemas import (
    AppointmentOut,
    DoctorOut,
    DoctorRegister,
    PatientOut,
    UserOut,
)

router = APIRouter(prefix="/admin", tags=["admin"])

admin_only = require_role(Role.admin)


@router.get("/users", response_model=list[UserOut])
def get_all_users(db: Session = Depends(get_db), _admin=Depends(admin_only)):
    return crud.list_users(db)


@router.delete("/users/{user_id}")
def deactivate_user(user_id: int, db: Session = Depends(get_db), _admin=Depends(admin_only)):
    user = crud.deactivate_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return {"detail": f"User {user.username} deactivated"}


@router.post("/doctors", response_model=DoctorOut, status_code=201)
def create_doctor(payload: DoctorRegister, db: Session = Depends(get_db), _admin=Depends(admin_only)):
    if crud.get_user_by_username(db, payload.username):
        raise HTTPException(status_code=400, detail="Username already exists")
    if crud.get_user_by_email(db, payload.email):
        raise HTTPException(status_code=400, detail="Email already registered")

    user = crud.create_user(
        db,
        full_name=payload.full_name,
        username=payload.username,
        email=payload.email,
        password=payload.password,
        role=Role.doctor,
    )
    profile = crud.create_doctor_profile(
        db,
        user_id=user.id,
        specialization=payload.specialization,
        phone=payload.phone,
        bio=payload.bio,
    )
    return profile


@router.get("/doctors", response_model=list[DoctorOut])
def get_all_doctors(db: Session = Depends(get_db), _admin=Depends(admin_only)):
    return crud.list_doctors(db)


@router.get("/patients", response_model=list[PatientOut])
def get_all_patients(db: Session = Depends(get_db), _admin=Depends(admin_only)):
    return crud.list_patients(db)


@router.get("/appointments", response_model=list[AppointmentOut])
def get_all_appointments(db: Session = Depends(get_db), _admin=Depends(admin_only)):
    return crud.list_appointments(db)
