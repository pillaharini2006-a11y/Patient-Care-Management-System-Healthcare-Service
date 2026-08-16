from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, SmallInteger, String, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import DiagnosisSeverity, DiagnosisStatus
from app.models.mixins import PKMixin, PublicIdMixin, TimestampMixin


class MedicalRecord(PKMixin, PublicIdMixin, TimestampMixin, Base):
    __tablename__ = "medical_records"

    patient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("patient_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    doctor_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("doctor_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    appointment_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("appointments.id", ondelete="SET NULL"), index=True
    )
    visit_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    chief_complaint: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    updated_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))

    patient = relationship("PatientProfile")
    doctor = relationship("DoctorProfile")
    appointment = relationship("Appointment")
    diagnoses = relationship("Diagnosis", back_populates="medical_record", cascade="all, delete-orphan")
    prescriptions = relationship("Prescription", back_populates="medical_record", cascade="all, delete-orphan")


class Diagnosis(PKMixin, PublicIdMixin, TimestampMixin, Base):
    __tablename__ = "diagnoses"

    medical_record_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("medical_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    diagnosis_code: Mapped[str | None] = mapped_column(String(20), index=True)  # ICD-10
    diagnosis_name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    severity: Mapped[DiagnosisSeverity | None] = mapped_column(SAEnum(DiagnosisSeverity, name="diagnosis_severity"))
    status: Mapped[DiagnosisStatus] = mapped_column(
        SAEnum(DiagnosisStatus, name="diagnosis_status"), default=DiagnosisStatus.active, nullable=False
    )
    diagnosed_date: Mapped[date] = mapped_column(Date, nullable=False)

    medical_record = relationship("MedicalRecord", back_populates="diagnoses")
    prescriptions = relationship("Prescription", back_populates="diagnosis")


class Prescription(PKMixin, PublicIdMixin, TimestampMixin, Base):
    __tablename__ = "prescriptions"

    medical_record_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("medical_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    diagnosis_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("diagnoses.id", ondelete="SET NULL")
    )
    doctor_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("doctor_profiles.id", ondelete="RESTRICT"), nullable=False)
    patient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("patient_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    prescribed_date: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)

    medical_record = relationship("MedicalRecord", back_populates="prescriptions")
    diagnosis = relationship("Diagnosis", back_populates="prescriptions")
    patient = relationship("PatientProfile")
    doctor = relationship("DoctorProfile")
    items = relationship("PrescriptionItem", back_populates="prescription", cascade="all, delete-orphan")


class PrescriptionItem(PKMixin, Base):
    __tablename__ = "prescription_items"
    __table_args__ = (CheckConstraint("duration_days > 0", name="duration_days"),)

    prescription_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("prescriptions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    medicine_name: Mapped[str] = mapped_column(String(200), nullable=False)
    dosage: Mapped[str] = mapped_column(String(100), nullable=False)
    frequency: Mapped[str] = mapped_column(String(100), nullable=False)
    route: Mapped[str | None] = mapped_column(String(50))
    duration_days: Mapped[int | None] = mapped_column(SmallInteger)
    timing: Mapped[str | None] = mapped_column(String(100))
    instructions: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.current_timestamp(), nullable=False)

    prescription = relationship("Prescription", back_populates="items")
