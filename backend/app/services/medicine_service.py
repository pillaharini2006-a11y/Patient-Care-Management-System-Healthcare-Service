from __future__ import annotations

import os
import uuid as uuid_pkg

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.core.logging import get_logger
from app.models.enums import UserRole
from app.models.medicine import Medicine
from app.models.user import User
from app.repositories.medicine_repository import MedicineRepository
from app.schemas.medicine import MedicineCreateRequest, MedicineUpdateRequest

logger = get_logger(__name__)


class MedicineService:
    def __init__(self, medicine_repository: MedicineRepository) -> None:
        self._medicines = medicine_repository
        self._settings = get_settings()

    def _save_image(self, content: bytes, original_filename: str) -> str:
        upload_dir = os.path.join(self._settings.LOCAL_UPLOAD_DIR, "medicines")
        os.makedirs(upload_dir, exist_ok=True)
        ext = os.path.splitext(original_filename)[1] or ".jpg"
        unique_name = f"{uuid_pkg.uuid4().hex}{ext.lower()}"
        file_path = os.path.join(upload_dir, unique_name)
        with open(file_path, "wb") as f:
            f.write(content)
        return f"medicines/{unique_name}"

    def create_medicine(
        self,
        payload: MedicineCreateRequest,
        *,
        image_bytes: bytes | None = None,
        image_filename: str | None = None,
        current_user: User,
    ) -> Medicine:
        if current_user.role != UserRole.admin:
            raise PermissionDeniedError("Only administrators can add medicines to the medical shop")

        image_url = payload.image_url
        if image_bytes and image_filename:
            image_url = self._save_image(image_bytes, image_filename)

        medicine = Medicine(
            name=payload.name,
            category=payload.category,
            price=payload.price,
            stock_quantity=payload.stock_quantity,
            manufacturer=payload.manufacturer,
            dosage_strength=payload.dosage_strength,
            description=payload.description,
            image_url=image_url,
            is_available=payload.is_available,
        )
        created = self._medicines.create(medicine)
        self._medicines.db.commit()
        logger.info("medicine_created", medicine_id=created.id, name=created.name)
        return created

    def update_medicine(
        self,
        medicine_uuid: uuid_pkg.UUID,
        payload: MedicineUpdateRequest,
        *,
        image_bytes: bytes | None = None,
        image_filename: str | None = None,
        current_user: User,
    ) -> Medicine:
        if current_user.role != UserRole.admin:
            raise PermissionDeniedError("Only administrators can update medicines in the medical shop")

        medicine = self._medicines.get_by_uuid(medicine_uuid)
        if medicine is None:
            raise NotFoundError("Medicine not found")

        if image_bytes and image_filename:
            medicine.image_url = self._save_image(image_bytes, image_filename)
        elif payload.image_url is not None:
            medicine.image_url = payload.image_url

        if payload.name is not None:
            medicine.name = payload.name
        if payload.category is not None:
            medicine.category = payload.category
        if payload.price is not None:
            medicine.price = payload.price
        if payload.stock_quantity is not None:
            medicine.stock_quantity = payload.stock_quantity
        if payload.manufacturer is not None:
            medicine.manufacturer = payload.manufacturer
        if payload.dosage_strength is not None:
            medicine.dosage_strength = payload.dosage_strength
        if payload.description is not None:
            medicine.description = payload.description
        if payload.is_available is not None:
            medicine.is_available = payload.is_available

        self._medicines.db.commit()
        self._medicines.db.refresh(medicine)
        logger.info("medicine_updated", medicine_id=medicine.id, name=medicine.name)
        return medicine

    def delete_medicine(self, medicine_uuid: uuid_pkg.UUID, *, current_user: User) -> None:
        if current_user.role != UserRole.admin:
            raise PermissionDeniedError("Only administrators can delete medicines from the medical shop")

        medicine = self._medicines.get_by_uuid(medicine_uuid)
        if medicine is None:
            raise NotFoundError("Medicine not found")

        self._medicines.delete(medicine)
        self._medicines.db.commit()
        logger.info("medicine_deleted", medicine_id=medicine.id)

    def list_medicines(
        self, *, search: str | None = None, category: str | None = None, limit: int = 50, offset: int = 0
    ) -> tuple[list[Medicine], int]:
        return self._medicines.list_medicines(search=search, category=category, limit=limit, offset=offset)

    def get_medicine(self, medicine_uuid: uuid_pkg.UUID) -> Medicine:
        medicine = self._medicines.get_by_uuid(medicine_uuid)
        if medicine is None:
            raise NotFoundError("Medicine not found")
        return medicine
