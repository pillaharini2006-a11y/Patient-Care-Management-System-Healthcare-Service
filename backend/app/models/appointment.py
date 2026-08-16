from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import AppointmentStatus, AppointmentType
from app.models.mixins import PKMixin, PublicIdMixin, TimestampMixin


class Appointment(PKMixin, PublicIdMixin, TimestampMixin, Base):
    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("doctor_id", "scheduled_at"),
        CheckConstraint("duration_minutes > 0", name="duration"),
    )

    patient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("patient_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    doctor_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("doctor_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    parent_appointment_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("appointments.id", ondelete="SET NULL")
    )
    appointment_type: Mapped[AppointmentType] = mapped_column(
        SAEnum(AppointmentType, name="appointment_type"), default=AppointmentType.regular, nullable=False
    )
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(SmallInteger, default=30, nullable=False)
    status: Mapped[AppointmentStatus] = mapped_column(
        SAEnum(AppointmentStatus, name="appointment_status"), default=AppointmentStatus.scheduled, nullable=False
    )
    reason: Mapped[str | None] = mapped_column(String(500))
    cancellation_reason: Mapped[str | None] = mapped_column(String(500))
    consultation_notes: Mapped[str | None] = mapped_column(Text)

    patient = relationship("PatientProfile", back_populates="appointments")
    doctor = relationship("DoctorProfile", back_populates="appointments")
    parent_appointment = relationship("Appointment", remote_side="Appointment.id", backref="follow_ups")
