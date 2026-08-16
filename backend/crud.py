from typing import Optional

from sqlalchemy.orm import Session

from auth import hash_password
from models import (
    Appointment,
    AppointmentStatus,
    DoctorProfile,
    MedicalRecord,
    PatientProfile,
    Role,
    User,
)


# ---------- Users ----------
def get_user_by_username(db: Session, username: str) -> Optional[User]:
    return db.query(User).filter(User.username == username).first()


def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(User.email == email).first()


def create_user(db: Session, full_name: str, username: str, email: str, password: str, role: Role) -> User:
    user = User(
        full_name=full_name,
        username=username,
        email=email,
        hashed_password=hash_password(password),
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def list_users(db: Session):
    return db.query(User).all()


def deactivate_user(db: Session, user_id: int) -> Optional[User]:
    user = db.query(User).filter(User.id == user_id).first()
    if user:
        user.is_active = 0
        db.commit()
        db.refresh(user)
    return user


# ---------- Doctors ----------
def create_doctor_profile(db: Session, user_id: int, specialization: str, phone: str, bio: str) -> DoctorProfile:
    profile = DoctorProfile(user_id=user_id, specialization=specialization, phone=phone, bio=bio)
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def list_doctors(db: Session):
    return db.query(DoctorProfile).all()


def get_doctor_profile(db: Session, doctor_id: int) -> Optional[DoctorProfile]:
    return db.query(DoctorProfile).filter(DoctorProfile.id == doctor_id).first()


def get_doctor_profile_by_user(db: Session, user_id: int) -> Optional[DoctorProfile]:
    return db.query(DoctorProfile).filter(DoctorProfile.user_id == user_id).first()


# ---------- Patients ----------
def create_patient_profile(
    db: Session,
    user_id: int,
    date_of_birth: str = None,
    gender: str = None,
    phone: str = None,
    address: str = None,
    blood_group: str = None,
) -> PatientProfile:
    profile = PatientProfile(
        user_id=user_id,
        date_of_birth=date_of_birth,
        gender=gender,
        phone=phone,
        address=address,
        blood_group=blood_group,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def list_patients(db: Session):
    return db.query(PatientProfile).all()


def get_patient_profile(db: Session, patient_id: int) -> Optional[PatientProfile]:
    return db.query(PatientProfile).filter(PatientProfile.id == patient_id).first()


def get_patient_profile_by_user(db: Session, user_id: int) -> Optional[PatientProfile]:
    return db.query(PatientProfile).filter(PatientProfile.user_id == user_id).first()


def update_patient_profile(db: Session, patient_id: int, updates: dict) -> Optional[PatientProfile]:
    profile = get_patient_profile(db, patient_id)
    if profile:
        for key, value in updates.items():
            if value is not None:
                setattr(profile, key, value)
        db.commit()
        db.refresh(profile)
    return profile


# ---------- Appointments ----------
def create_appointment(db: Session, patient_id: int, doctor_id: int, appointment_date, reason: str) -> Appointment:
    appointment = Appointment(
        patient_id=patient_id,
        doctor_id=doctor_id,
        appointment_date=appointment_date,
        reason=reason,
        status=AppointmentStatus.pending,
    )
    db.add(appointment)
    db.commit()
    db.refresh(appointment)
    return appointment


def list_appointments(db: Session):
    return db.query(Appointment).all()


def list_appointments_for_doctor(db: Session, doctor_id: int):
    return db.query(Appointment).filter(Appointment.doctor_id == doctor_id).all()


def list_appointments_for_patient(db: Session, patient_id: int):
    return db.query(Appointment).filter(Appointment.patient_id == patient_id).all()


def get_appointment(db: Session, appointment_id: int) -> Optional[Appointment]:
    return db.query(Appointment).filter(Appointment.id == appointment_id).first()


def update_appointment_status(db: Session, appointment_id: int, status: AppointmentStatus) -> Optional[Appointment]:
    appointment = get_appointment(db, appointment_id)
    if appointment:
        appointment.status = status
        db.commit()
        db.refresh(appointment)
    return appointment


# ---------- Medical Records ----------
def create_medical_record(
    db: Session,
    patient_id: int,
    doctor_id: int,
    diagnosis: str,
    prescription: str,
    notes: str,
    file_path: str = None,
) -> MedicalRecord:
    record = MedicalRecord(
        patient_id=patient_id,
        doctor_id=doctor_id,
        diagnosis=diagnosis,
        prescription=prescription,
        notes=notes,
        file_path=file_path,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def list_records_for_patient(db: Session, patient_id: int):
    return db.query(MedicalRecord).filter(MedicalRecord.patient_id == patient_id).all()


def list_records_for_doctor(db: Session, doctor_id: int):
    return db.query(MedicalRecord).filter(MedicalRecord.doctor_id == doctor_id).all()
