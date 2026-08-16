from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import StorageBackendType
from app.models.mixins import PKMixin, PublicIdMixin


class File(PKMixin, PublicIdMixin, Base):
    """Generic attachment metadata. Referenced by MedicalReport/SurgeryHistory,
    or linked directly to a MedicalRecord as a general visit attachment."""

    __tablename__ = "files"
    __table_args__ = (CheckConstraint("file_size_bytes > 0", name="file_size_bytes"),)

    uploaded_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    medical_record_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("medical_records.id", ondelete="SET NULL"), index=True
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    storage_backend: Mapped[StorageBackendType] = mapped_column(
        SAEnum(StorageBackendType, name="storage_backend_type"), default=StorageBackendType.local, nullable=False
    )
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.current_timestamp(), nullable=False)

    uploader = relationship("User")
