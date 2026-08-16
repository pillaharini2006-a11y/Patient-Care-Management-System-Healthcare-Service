"""Data access for `MedicalRecord`/`Diagnosis` (Module 12).

Every read eager-loads `.patient`/`.doctor` (+ `.user`) and `.diagnoses`,
since both response DTOs need patient/doctor names and the diagnosis list.
"""

from __future__ import annotations

import uuid as uuid_pkg

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from app.models.appointment import Appointment
from app.models.medical_record import Diagnosis, MedicalRecord
from app.repositories.base import BaseRepository

_EAGER = (
    joinedload(MedicalRecord.patient),
    joinedload(MedicalRecord.doctor),
    joinedload(MedicalRecord.appointment),
    selectinload(MedicalRecord.diagnoses),
)


class MedicalRecordRepository(BaseRepository[MedicalRecord]):
    model = MedicalRecord

    def get_by_uuid(self, record_uuid: uuid_pkg.UUID) -> MedicalRecord | None:
        stmt = select(MedicalRecord).options(*_EAGER).where(MedicalRecord.uuid == record_uuid)
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def list_by_patient(self, *, patient_id: int, limit: int, offset: int) -> tuple[list[MedicalRecord], int]:
        return self._list_filtered(patient_id=patient_id, doctor_id=None, limit=limit, offset=offset)

    def list_by_doctor_for_patient(
        self, *, doctor_id: int, patient_id: int, limit: int, offset: int
    ) -> tuple[list[MedicalRecord], int]:
        return self._list_filtered(patient_id=patient_id, doctor_id=doctor_id, limit=limit, offset=offset)

    def _list_filtered(
        self, *, patient_id: int | None, doctor_id: int | None, limit: int, offset: int
    ) -> tuple[list[MedicalRecord], int]:
        conditions = []
        if patient_id is not None:
            conditions.append(MedicalRecord.patient_id == patient_id)
        if doctor_id is not None:
            conditions.append(MedicalRecord.doctor_id == doctor_id)

        count_stmt = select(func.count(MedicalRecord.id))
        page_stmt = select(MedicalRecord).options(*_EAGER)
        for cond in conditions:
            count_stmt = count_stmt.where(cond)
            page_stmt = page_stmt.where(cond)

        total = self.db.execute(count_stmt).scalar_one()
        page_stmt = page_stmt.order_by(MedicalRecord.visit_date.desc()).limit(limit).offset(offset)
        items = list(self.db.execute(page_stmt).unique().scalars().all())
        return items, total

    def resolve_appointment_id(self, appointment_uuid: uuid_pkg.UUID) -> int | None:
        """Resolve an appointment's public UUID to its internal id, or None if unknown."""
        stmt = select(Appointment.id).where(Appointment.uuid == appointment_uuid)
        return self.db.execute(stmt).scalar_one_or_none()


class DiagnosisRepository(BaseRepository[Diagnosis]):
    model = Diagnosis
