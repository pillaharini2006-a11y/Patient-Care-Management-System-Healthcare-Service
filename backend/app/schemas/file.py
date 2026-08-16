"""File attachment DTOs (Module 19)."""

from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.file import File


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    original_filename: str
    content_type: str
    file_size_bytes: int
    created_at: datetime

    @classmethod
    def from_model(cls, file: File) -> "FileOut":
        return cls(
            id=file.uuid,
            original_filename=file.original_filename,
            content_type=file.content_type,
            file_size_bytes=file.file_size_bytes,
            created_at=file.created_at,
        )
