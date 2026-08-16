from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr

from models import AppointmentStatus, Role


# ---------- Auth ----------
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: Role
    full_name: str
    user_id: int


class LoginRequest(BaseModel):
    username: str
    password: str


# ---------- User ----------
class UserBase(BaseModel):
    full_name: str
    username: str
    email: EmailStr


class UserCreate(UserBase):
    password: str
    role: Role


class UserOut(UserBase):
    id: int
    role: Role
    is_active: int
    created_at: datetime

    class Config:
        from_attributes = True


# ---------- Doctor ----------
class DoctorProfileCreate(BaseModel):
    specialization: Optional[str] = None
    phone: Optional[str] = None
    bio: Optional[str] = None


class DoctorRegister(UserCreate):
    specialization: Optional[str] = None
    phone: Optional[str] = None
    bio: Optional[str] = None


class DoctorOut(BaseModel):
    id: int
    user: UserOut
    specialization: Optional[str]
    phone: Optional[str]
    bio: Optional[str]

    class Config:
        from_attributes = True


# ---------- Patient ----------
class PatientProfileUpdate(BaseModel):
    date_of_birth: Optional[str] = None
    gender: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    blood_group: Optional[str] = None


class PatientRegister(UserCreate):
    date_of_birth: Optional[str] = None
    gender: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    blood_group: Optional[str] = None


class PatientOut(BaseModel):
    id: int
    user: UserOut
    date_of_birth: Optional[str]
    gender: Optional[str]
    phone: Optional[str]
    address: Optional[str]
    blood_group: Optional[str]

    class Config:
        from_attributes = True


# ---------- Appointment ----------
class AppointmentCreate(BaseModel):
    doctor_id: int
    appointment_date: datetime
    reason: Optional[str] = None


class AppointmentStatusUpdate(BaseModel):
    status: AppointmentStatus


class AppointmentOut(BaseModel):
    id: int
    patient_id: int
    doctor_id: int
    appointment_date: datetime
    reason: Optional[str]
    status: AppointmentStatus
    created_at: datetime

    class Config:
        from_attributes = True


# ---------- Medical Record ----------
class MedicalRecordCreate(BaseModel):
    patient_id: int
    diagnosis: Optional[str] = None
    prescription: Optional[str] = None
    notes: Optional[str] = None


class MedicalRecordOut(BaseModel):
    id: int
    patient_id: int
    doctor_id: int
    diagnosis: Optional[str]
    prescription: Optional[str]
    notes: Optional[str]
    file_path: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


# ---------- Chatbot ----------
class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    reply: str
