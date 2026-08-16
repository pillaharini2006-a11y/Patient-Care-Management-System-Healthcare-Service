from __future__ import annotations

import uuid as uuid_pkg
from fastapi import APIRouter, Depends, File, Form, UploadFile, Response, status

from app.api.v1.deps import get_current_user, get_medicine_service, require_admin
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.medicine import MedicineCreateRequest, MedicineOut, MedicineUpdateRequest
from app.services.medicine_service import MedicineService
from app.utils.pagination import PaginationParams, pagination_params

router = APIRouter(prefix="/medicines", tags=["medicines"])


@router.post("", response_model=MedicineOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
async def create_medicine(
    name: str = Form(...),
    category: str = Form("General"),
    price: float = Form(...),
    stock_quantity: int = Form(0),
    manufacturer: str | None = Form(None),
    dosage_strength: str | None = Form(None),
    description: str | None = Form(None),
    is_available: bool = Form(True),
    image: UploadFile | None = File(None),
    current_user: User = Depends(require_admin),
    service: MedicineService = Depends(get_medicine_service),
) -> MedicineOut:
    payload = MedicineCreateRequest(
        name=name,
        category=category,
        price=price,
        stock_quantity=stock_quantity,
        manufacturer=manufacturer or None,
        dosage_strength=dosage_strength or None,
        description=description or None,
        is_available=is_available,
    )
    image_bytes = await image.read() if image and image.filename else None
    image_filename = image.filename if image and image.filename else None

    medicine = service.create_medicine(
        payload, image_bytes=image_bytes, image_filename=image_filename, current_user=current_user
    )
    return MedicineOut.from_model(medicine)


@router.put("/{medicine_uuid}", response_model=MedicineOut, dependencies=[Depends(require_admin)])
async def update_medicine(
    medicine_uuid: uuid_pkg.UUID,
    name: str | None = Form(None),
    category: str | None = Form(None),
    price: float | None = Form(None),
    stock_quantity: int | None = Form(None),
    manufacturer: str | None = Form(None),
    dosage_strength: str | None = Form(None),
    description: str | None = Form(None),
    is_available: bool | None = Form(None),
    image: UploadFile | None = File(None),
    current_user: User = Depends(require_admin),
    service: MedicineService = Depends(get_medicine_service),
) -> MedicineOut:
    payload = MedicineUpdateRequest(
        name=name,
        category=category,
        price=price,
        stock_quantity=stock_quantity,
        manufacturer=manufacturer,
        dosage_strength=dosage_strength,
        description=description,
        is_available=is_available,
    )
    image_bytes = await image.read() if image and image.filename else None
    image_filename = image.filename if image and image.filename else None

    medicine = service.update_medicine(
        medicine_uuid, payload, image_bytes=image_bytes, image_filename=image_filename, current_user=current_user
    )
    return MedicineOut.from_model(medicine)


@router.delete("/{medicine_uuid}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_admin)])
def delete_medicine(
    medicine_uuid: uuid_pkg.UUID,
    current_user: User = Depends(require_admin),
    service: MedicineService = Depends(get_medicine_service),
) -> Response:
    service.delete_medicine(medicine_uuid, current_user=current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("", response_model=PaginatedResponse[MedicineOut])
def list_medicines(
    search: str | None = None,
    category: str | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    _current_user: User = Depends(get_current_user),
    service: MedicineService = Depends(get_medicine_service),
) -> PaginatedResponse[MedicineOut]:
    items, total = service.list_medicines(
        search=search, category=category, limit=pagination.limit, offset=pagination.offset
    )
    return PaginatedResponse[MedicineOut](
        items=[MedicineOut.from_model(m) for m in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{medicine_uuid}", response_model=MedicineOut)
def get_medicine(
    medicine_uuid: uuid_pkg.UUID,
    _current_user: User = Depends(get_current_user),
    service: MedicineService = Depends(get_medicine_service),
) -> MedicineOut:
    medicine = service.get_medicine(medicine_uuid)
    return MedicineOut.from_model(medicine)
