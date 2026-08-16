from datetime import date, datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import MetricType, ReportType
from app.models.mixins import PKMixin, PublicIdMixin, TimestampMixin


class MedicalReport(PKMixin, PublicIdMixin, TimestampMixin, Base):
    __tablename__ = "medical_reports"

    patient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("patient_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    doctor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("doctor_profiles.id", ondelete="SET NULL"))
    medical_record_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("medical_records.id", ondelete="SET NULL")
    )
    file_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("files.id", ondelete="SET NULL"))
    report_type: Mapped[ReportType] = mapped_column(SAEnum(ReportType, name="report_type"), nullable=False, index=True)
    report_name: Mapped[str] = mapped_column(String(255), nullable=False)
    report_date: Mapped[date] = mapped_column(nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)

    patient = relationship("PatientProfile")
    doctor = relationship("DoctorProfile")
    file = relationship("File")


class SurgeryHistory(PKMixin, PublicIdMixin, TimestampMixin, Base):
    __tablename__ = "surgery_history"

    patient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("patient_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    doctor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("doctor_profiles.id", ondelete="SET NULL"))
    file_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("files.id", ondelete="SET NULL"))
    surgery_name: Mapped[str] = mapped_column(String(255), nullable=False)
    surgery_date: Mapped[date] = mapped_column(nullable=False)
    hospital_name: Mapped[str | None] = mapped_column(String(200))
    surgeon_notes: Mapped[str | None] = mapped_column(Text)
    complications: Mapped[str | None] = mapped_column(Text)

    patient = relationship("PatientProfile")
    doctor = relationship("DoctorProfile")
    file = relationship("File")


class HealthMetric(PKMixin, Base):
    """One row per vital-sign reading (type + value + unit) rather than one
    column per metric — avoids a wide, mostly-NULL table and lets new metric
    types be added without a schema migration (see DATABASE_DESIGN.md §2)."""

    __tablename__ = "health_metrics"
    __table_args__ = (Index("ix_health_metrics_patient_type_time", "patient_id", "metric_type", "recorded_at"),)

    patient_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("patient_profiles.id", ondelete="RESTRICT"), nullable=False
    )
    recorded_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    metric_type: Mapped[MetricType] = mapped_column(SAEnum(MetricType, name="metric_type"), nullable=False)
    value: Mapped[float] = mapped_column(Numeric(7, 2), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.current_timestamp(), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.current_timestamp(), nullable=False)

    patient = relationship("PatientProfile")
    recorder = relationship("User")
