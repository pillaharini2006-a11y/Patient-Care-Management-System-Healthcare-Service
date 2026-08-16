"""Data access for `File` (Module 19)."""

from __future__ import annotations

import uuid as uuid_pkg

from sqlalchemy import func, select

from app.models.file import File
from app.repositories.base import BaseRepository


class FileRepository(BaseRepository[File]):
    model = File

    def get_by_uuid(self, file_uuid: uuid_pkg.UUID) -> File | None:
        stmt = select(File).where(File.uuid == file_uuid)
        return self.db.execute(stmt).scalar_one_or_none()

    def list_by_uploader(self, *, user_id: int, limit: int, offset: int) -> tuple[list[File], int]:
        count_stmt = select(func.count(File.id)).where(File.uploaded_by == user_id)
        page_stmt = (
            select(File).where(File.uploaded_by == user_id).order_by(File.created_at.desc()).limit(limit).offset(offset)
        )
        total = self.db.execute(count_stmt).scalar_one()
        items = list(self.db.execute(page_stmt).scalars().all())
        return items, total
