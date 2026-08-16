from __future__ import annotations

import uuid as uuid_pkg

from sqlalchemy import func, select

from app.models.medicine import Medicine
from app.repositories.base import BaseRepository


class MedicineRepository(BaseRepository[Medicine]):
    model = Medicine

    def get_by_uuid(self, medicine_uuid: uuid_pkg.UUID) -> Medicine | None:
        stmt = select(Medicine).where(Medicine.uuid == medicine_uuid)
        return self.db.execute(stmt).scalar_one_or_none()

    def list_medicines(
        self,
        *,
        search: str | None = None,
        category: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Medicine], int]:
        count_stmt = select(func.count(Medicine.id))
        page_stmt = select(Medicine).order_by(Medicine.name.asc())

        if search:
            pattern = f"%{search}%"
            filter_cond = (Medicine.name.ilike(pattern)) | (Medicine.category.ilike(pattern)) | (Medicine.manufacturer.ilike(pattern))
            count_stmt = count_stmt.where(filter_cond)
            page_stmt = page_stmt.where(filter_cond)

        if category:
            count_stmt = count_stmt.where(Medicine.category == category)
            page_stmt = page_stmt.where(Medicine.category == category)

        total = self.db.execute(count_stmt).scalar_one()
        items = list(self.db.execute(page_stmt.limit(limit).offset(offset)).scalars().all())
        return items, total
