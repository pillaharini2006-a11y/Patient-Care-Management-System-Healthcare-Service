from datetime import date, time

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Date, ForeignKey, SmallInteger, String, Text, Time, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import PKMixin, PublicIdMixin, TimestampMixin


class HospitalInformation(PKMixin, PublicIdMixin, TimestampMixin, Base):
    __tablename__ = "hospital_information"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    registration_number: Mapped[str | None] = mapped_column(String(100), unique=True)
    # `Text`, not a bare unbounded `String` — the latter compiled fine on
    # PostgreSQL (unbounded VARCHAR) but MySQL requires an explicit length
    # on VARCHAR; `Text` is also what docs/DATABASE_DESIGN.md/schema.sql
    # documented for this column, so this also fixes a pre-existing
    # model/schema-doc drift, not just a MySQL portability issue.
    address: Mapped[str] = mapped_column(Text, nullable=False)
    city: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(255))
    website: Mapped[str | None] = mapped_column(String(255))
    established_date: Mapped[date | None] = mapped_column(Date)

    doctors = relationship("DoctorProfile", back_populates="hospital")


class DoctorAvailability(PKMixin, TimestampMixin, Base):
    __tablename__ = "doctor_availability"
    __table_args__ = (
        UniqueConstraint("doctor_id", "day_of_week", "start_time"),
        CheckConstraint("day_of_week BETWEEN 0 AND 6", name="day_of_week"),
        CheckConstraint("end_time > start_time", name="time_range"),
        CheckConstraint("slot_duration_minutes > 0", name="slot_duration"),
    )

    doctor_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("doctor_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    day_of_week: Mapped[int] = mapped_column(SmallInteger, nullable=False)  # 0=Mon .. 6=Sun
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    slot_duration_minutes: Mapped[int] = mapped_column(SmallInteger, default=30, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    doctor = relationship("DoctorProfile", back_populates="availability")
