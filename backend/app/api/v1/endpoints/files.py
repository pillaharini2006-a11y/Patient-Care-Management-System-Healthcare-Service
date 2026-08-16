"""File upload/download endpoints (Module 19).

Uploading is open to any authenticated role (uploaded_by = self); linking
to a `medical_record_id` at upload time is restricted to doctors/admins in
the service layer's realistic use (a patient has no medical record to
attach to). Downloads re-check authorization per file, never served from
a public/static path (ARCHITECTURE.md §8).
"""

from __future__ import annotations

import uuid as uuid_pkg

from fastapi import APIRouter, Depends, File as FastAPIFile, UploadFile, status
from fastapi.responses import FileResponse

from app.api.v1.deps import get_current_user, get_file_service
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.file import FileOut
from app.services.file_service import FileService
from app.utils.pagination import PaginationParams, pagination_params

router = APIRouter(prefix="/files", tags=["files"])


@router.post("/upload", response_model=FileOut, status_code=status.HTTP_201_CREATED)
async def upload_file(
    upload: UploadFile = FastAPIFile(...),
    medical_record_id: uuid_pkg.UUID | None = None,
    current_user: User = Depends(get_current_user),
    service: FileService = Depends(get_file_service),
) -> FileOut:
    """Upload a file, optionally linked to a medical record (by its public id) the caller may act on."""
    content = await upload.read()
    created = service.upload(
        content=content,
        original_filename=upload.filename or "upload",
        content_type=upload.content_type or "application/octet-stream",
        current_user=current_user,
        medical_record_uuid=medical_record_id,
    )
    return FileOut.from_model(created)


@router.get("/mine", response_model=PaginatedResponse[FileOut])
def list_my_files(
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(get_current_user),
    service: FileService = Depends(get_file_service),
) -> PaginatedResponse[FileOut]:
    items, total = service.list_mine(current_user=current_user, limit=pagination.limit, offset=pagination.offset)
    return PaginatedResponse[FileOut](
        items=[FileOut.from_model(f) for f in items], total=total, limit=pagination.limit, offset=pagination.offset
    )


@router.get("/{file_uuid}/download")
def download_file(
    file_uuid: uuid_pkg.UUID,
    current_user: User = Depends(get_current_user),
    service: FileService = Depends(get_file_service),
) -> FileResponse:
    file, path = service.get_for_download(file_uuid, current_user=current_user)
    return FileResponse(path=path, filename=file.original_filename, media_type=file.content_type)
