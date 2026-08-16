"""File upload/download business logic (Module 19).

Authorization for download: the uploader may always download their own
file; if the file is linked to a `medical_record`, the same three-way
check `MedicalRecordService` uses applies (patient owns it / treating
doctor / admin) — duplicated here rather than calling through to
`MedicalRecordService` because that service's `get_record` needs a
record UUID, not the internal id a `File` row carries, and re-resolving
just to borrow the check would cost an extra query for no benefit.
"""

from __future__ import annotations

import uuid as uuid_pkg
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.authorization import ensure_owner
from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.core.logging import get_logger
from app.models.enums import UserRole
from app.models.file import File
from app.models.medical_record import MedicalRecord
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.doctor_repository import DoctorRepository
from app.repositories.file_repository import FileRepository
from app.repositories.medical_record_repository import MedicalRecordRepository
from app.utils.file_storage import LocalFileStorage

logger = get_logger(__name__)


class FileService:
    def __init__(
        self,
        *,
        file_repository: FileRepository,
        medical_record_repository: MedicalRecordRepository,
        doctor_repository: DoctorRepository,
        appointment_repository: AppointmentRepository,
        storage: LocalFileStorage,
    ) -> None:
        self._files = file_repository
        self._records = medical_record_repository
        self._doctors = doctor_repository
        self._appointments = appointment_repository
        self._storage = storage

    def upload(
        self,
        *,
        content: bytes,
        original_filename: str,
        content_type: str,
        current_user: User,
        medical_record_uuid: uuid_pkg.UUID | None = None,
    ) -> File:
        """Upload a file, optionally attaching it to a medical record.

        Args:
            content: Raw file bytes.
            original_filename: Client-supplied filename (display only).
            content_type: Client-supplied MIME type.
            current_user: The authenticated uploader.
            medical_record_uuid: The record's public UUID to attach to, if
                any — resolved and ownership-checked here (the authoring
                doctor, or an admin) rather than accepting an internal id
                from the client (ARCHITECTURE.md §5/§14).

        Returns:
            The created `File` row.

        Raises:
            NotFoundError: If `medical_record_uuid` doesn't resolve.
            PermissionDeniedError: If the caller isn't the record's
                authoring doctor or an admin.
        """
        medical_record_id = None
        if medical_record_uuid is not None:
            record = self._records.get_by_uuid(medical_record_uuid)
            if record is None:
                raise NotFoundError("Medical record not found")
            if current_user.role != UserRole.admin:
                doctor_profile = self._doctors.get_by_user_id(current_user.id)
                if doctor_profile is None or doctor_profile.id != record.doctor_id:
                    raise PermissionDeniedError("Only the authoring doctor may attach files to this medical_record")
            medical_record_id = record.id

        storage_key, checksum = self._storage.save(content=content, original_filename=original_filename)
        file = File(
            uploaded_by=current_user.id,
            medical_record_id=medical_record_id,
            original_filename=original_filename,
            storage_key=storage_key,
            content_type=content_type,
            file_size_bytes=len(content),
            checksum_sha256=checksum,
        )
        created = self._files.create(file)
        self._files.db.commit()
        logger.info("file_uploaded", file_id=created.id, uploaded_by=current_user.id, size_bytes=len(content))
        return created

    def list_mine(self, *, current_user: User, limit: int, offset: int) -> tuple[list[File], int]:
        return self._files.list_by_uploader(user_id=current_user.id, limit=limit, offset=offset)

    def get_for_download(self, file_uuid: uuid_pkg.UUID, *, current_user: User) -> tuple[File, Path]:
        file = self._files.get_by_uuid(file_uuid)
        if file is None:
            raise NotFoundError("File not found")

        self._authorize_download(file, current_user=current_user)
        return file, self._storage.path_for(file.storage_key)

    def _authorize_download(self, file: File, *, current_user: User) -> None:
        if file.uploaded_by == current_user.id:
            return

        if file.medical_record_id is None:
            raise PermissionDeniedError("You do not have permission to access this file")

        stmt = (
            select(MedicalRecord)
            .options(joinedload(MedicalRecord.patient), joinedload(MedicalRecord.doctor))
            .where(MedicalRecord.id == file.medical_record_id)
        )
        record = self._files.db.execute(stmt).unique().scalar_one_or_none()
        if record is None:
            raise PermissionDeniedError("You do not have permission to access this file")

        if current_user.role == UserRole.admin:
            return
        if current_user.role == UserRole.doctor:
            doctor_profile = self._doctors.get_by_user_id(current_user.id)
            treated = doctor_profile is not None and self._appointments.doctor_has_treated_patient(
                doctor_id=doctor_profile.id, patient_id=record.patient_id
            )
            if not treated:
                raise PermissionDeniedError("You do not have permission to access this file")
            return

        ensure_owner(
            current_user=current_user,
            resource_owner_user_id=record.patient.user_id,
            resource_type="file",
            resource_id=file.id,
            bypass_roles=(),
        )
