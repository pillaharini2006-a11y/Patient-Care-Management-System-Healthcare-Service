"""Data access for `MedicalReport`/`SurgeryHistory` (Module 15)."""

from __future__ import annotations

import uuid as uuid_pkg

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.models.reports import MedicalReport, SurgeryHistory
from app.repositories.base import BaseRepository

_REPORT_EAGER = (joinedload(MedicalReport.patient), joinedload(MedicalReport.doctor))
_SURGERY_EAGER = (joinedload(SurgeryHistory.patient), joinedload(SurgeryHistory.doctor))


class MedicalReportRepository(BaseRepository[MedicalReport]):
    model = MedicalReport

    def get_by_uuid(self, report_uuid: uuid_pkg.UUID) -> MedicalReport | None:
        stmt = select(MedicalReport).options(*_REPORT_EAGER).where(MedicalReport.uuid == report_uuid)
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def list_by_patient(self, *, patient_id: int, limit: int, offset: int) -> tuple[list[MedicalReport], int]:
        count_stmt = select(func.count(MedicalReport.id)).where(MedicalReport.patient_id == patient_id)
        page_stmt = (
            select(MedicalReport)
            .options(*_REPORT_EAGER)
            .where(MedicalReport.patient_id == patient_id)
            .order_by(MedicalReport.report_date.desc())
            .limit(limit)
            .offset(offset)
        )
        total = self.db.execute(count_stmt).scalar_one()
        items = list(self.db.execute(page_stmt).unique().scalars().all())
        return items, total


class SurgeryHistoryRepository(BaseRepository[SurgeryHistory]):
    model = SurgeryHistory

    def get_by_uuid(self, surgery_uuid: uuid_pkg.UUID) -> SurgeryHistory | None:
        stmt = select(SurgeryHistory).options(*_SURGERY_EAGER).where(SurgeryHistory.uuid == surgery_uuid)
        return self.db.execute(stmt).unique().scalar_one_or_none()

    def list_by_patient(self, *, patient_id: int, limit: int, offset: int) -> tuple[list[SurgeryHistory], int]:
        count_stmt = select(func.count(SurgeryHistory.id)).where(SurgeryHistory.patient_id == patient_id)
        page_stmt = (
            select(SurgeryHistory)
            .options(*_SURGERY_EAGER)
            .where(SurgeryHistory.patient_id == patient_id)
            .order_by(SurgeryHistory.surgery_date.desc())
            .limit(limit)
            .offset(offset)
        )
        total = self.db.execute(count_stmt).scalar_one()
        items = list(self.db.execute(page_stmt).unique().scalars().all())
        return items, total
