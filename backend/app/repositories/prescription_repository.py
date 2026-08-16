"""Data access for `Prescription`/`PrescriptionItem` (Module 13)."""

from __future__ import annotations

import uuid as uuid_pkg

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from app.models.medical_record import Diagnosis, MedicalRecord, Prescription, PrescriptionItem
from app.repositories.base import BaseRepository

_EAGER = (
    joinedload(Prescription.patient),
    joinedload(Prescription.doctor),
    joinedload(Prescription.medical_record),
    selectinload(Prescription.items),
)


class PrescriptionRepository(BaseRepository[Prescription]):
    model = Prescription

    def get_by_uuid(self, prescription_uuid: uuid_pkg.UUID) -> Prescription | None:
        stmt = select(Prescription).options(*_EAGER).where(Prescription.uuid == prescription_uuid)
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def list_by_patient(self, *, patient_id: int, limit: int, offset: int) -> tuple[list[Prescription], int]:
        return self._list_filtered(patient_id=patient_id, doctor_id=None, limit=limit, offset=offset)

    def list_by_doctor_for_patient(
        self, *, doctor_id: int, patient_id: int, limit: int, offset: int
    ) -> tuple[list[Prescription], int]:
        return self._list_filtered(patient_id=patient_id, doctor_id=doctor_id, limit=limit, offset=offset)

    def _list_filtered(
        self, *, patient_id: int | None, doctor_id: int | None, limit: int, offset: int
    ) -> tuple[list[Prescription], int]:
        conditions = []
        if patient_id is not None:
            conditions.append(Prescription.patient_id == patient_id)
        if doctor_id is not None:
            conditions.append(Prescription.doctor_id == doctor_id)

        count_stmt = select(func.count(Prescription.id))
        page_stmt = select(Prescription).options(*_EAGER)
        for cond in conditions:
            count_stmt = count_stmt.where(cond)
            page_stmt = page_stmt.where(cond)

        total = self.db.execute(count_stmt).scalar_one()
        page_stmt = page_stmt.order_by(Prescription.prescribed_date.desc()).limit(limit).offset(offset)
        items = list(self.db.execute(page_stmt).unique().scalars().all())
        return items, total

    def get_medical_record_by_uuid(self, record_uuid: uuid_pkg.UUID) -> MedicalRecord | None:
        stmt = select(MedicalRecord).where(MedicalRecord.uuid == record_uuid)
        return self.db.execute(stmt).scalar_one_or_none()

    def resolve_diagnosis_id(self, diagnosis_uuid: uuid_pkg.UUID) -> int | None:
        stmt = select(Diagnosis.id).where(Diagnosis.uuid == diagnosis_uuid)
        return self.db.execute(stmt).scalar_one_or_none()

    def add_item(self, item: PrescriptionItem) -> PrescriptionItem:
        self.db.add(item)
        return item

    def clear_items(self, prescription_id: int) -> None:
        stmt = select(PrescriptionItem).where(PrescriptionItem.prescription_id == prescription_id)
        items = self.db.execute(stmt).scalars().all()
        for item in items:
            self.db.delete(item)

    def delete_prescription(self, prescription: Prescription) -> None:
        self.db.delete(prescription)
        self.db.commit()
