from datetime import date

from sqlalchemy import BigInteger, CheckConstraint, Date, ForeignKey, Numeric, SmallInteger, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import BloodGroupType, GenderType
from app.models.mixins import PKMixin, PublicIdMixin, TimestampMixin


class AdminProfile(PKMixin, PublicIdMixin, TimestampMixin, Base):
    __tablename__ = "admin_profiles"
    __table_args__ = (CheckConstraint("access_level BETWEEN 1 AND 3", name="access_level"),)

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    department: Mapped[str | None] = mapped_column(String(100))
    access_level: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20))

    user = relationship("User", back_populates="admin_profile")


class DoctorProfile(PKMixin, PublicIdMixin, TimestampMixin, Base):
    __tablename__ = "doctor_profiles"
    __table_args__ = (
        CheckConstraint("years_of_experience >= 0", name="years_of_experience"),
        CheckConstraint("consultation_fee >= 0", name="consultation_fee"),
    )

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    hospital_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("hospital_information.id", ondelete="SET NULL"), index=True
    )
    specialization: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    license_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    years_of_experience: Mapped[int | None] = mapped_column(SmallInteger)
    consultation_fee: Mapped[float | None] = mapped_column(Numeric(10, 2))
    phone: Mapped[str | None] = mapped_column(String(20))
    qualification: Mapped[str | None] = mapped_column(String(255))
    bio: Mapped[str | None] = mapped_column(Text)

    user = relationship("User", back_populates="doctor_profile")
    hospital = relationship("HospitalInformation", back_populates="doctors")
    availability = relationship("DoctorAvailability", back_populates="doctor", cascade="all, delete-orphan")
    appointments = relationship("Appointment", back_populates="doctor")


class PatientProfile(PKMixin, PublicIdMixin, TimestampMixin, Base):
    __tablename__ = "patient_profiles"
    # No `CheckConstraint("date_of_birth <= CURRENT_DATE")` here (unlike the
    # original PostgreSQL design) — MySQL rejects non-deterministic
    # functions/keywords (CURRENT_DATE, NOW(), etc.) in CHECK constraint
    # expressions outright ("Function or expression ... cannot be used in
    # the CHECK clause"), discovered by actually running this migration
    # against a real MySQL 8 server. Enforced at the application boundary
    # instead: `PatientRegisterRequest._check_date_of_birth`
    # (app/schemas/auth.py) and `PatientProfileAdminUpdate` (app/schemas/
    # patient.py) both reject a future date of birth via a Pydantic
    # validator — see docs/DATABASE_DESIGN.md §15.2 for the full note.

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    date_of_birth: Mapped[date] = mapped_column(Date, nullable=False)
    gender: Mapped[GenderType] = mapped_column(SAEnum(GenderType, name="gender_type"), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(Text)
    blood_group: Mapped[BloodGroupType] = mapped_column(
        SAEnum(BloodGroupType, name="blood_group_type", values_callable=lambda e: [m.value for m in e]),
        default=BloodGroupType.unknown,
        nullable=False,
    )
    emergency_contact_name: Mapped[str | None] = mapped_column(String(150))
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(20))

    user = relationship("User", back_populates="patient_profile")
    appointments = relationship("Appointment", back_populates="patient")
