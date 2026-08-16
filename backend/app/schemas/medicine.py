from __future__ import annotations

import uuid as uuid_pkg
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.medicine import Medicine


class MedicineCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    category: str = Field(default="General", max_length=100)
    price: float = Field(gt=0)
    stock_quantity: int = Field(default=0, ge=0)
    manufacturer: str | None = Field(default=None, max_length=200)
    dosage_strength: str | None = Field(default=None, max_length=100)
    description: str | None = None
    image_url: str | None = None
    is_available: bool = True


class MedicineUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    category: str | None = Field(default=None, max_length=100)
    price: float | None = Field(default=None, gt=0)
    stock_quantity: int | None = Field(default=None, ge=0)
    manufacturer: str | None = None
    dosage_strength: str | None = None
    description: str | None = None
    image_url: str | None = None
    is_available: bool | None = None


class MedicineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid_pkg.UUID
    name: str
    category: str
    price: float
    stock_quantity: int
    manufacturer: str | None
    dosage_strength: str | None
    description: str | None
    image_url: str | None
    is_available: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, medicine: Medicine) -> "MedicineOut":
        return cls(
            id=medicine.uuid,
            name=medicine.name,
            category=medicine.category,
            price=float(medicine.price),
            stock_quantity=medicine.stock_quantity,
            manufacturer=medicine.manufacturer,
            dosage_strength=medicine.dosage_strength,
            description=medicine.description,
            image_url=medicine.image_url,
            is_available=medicine.is_available,
            created_at=medicine.created_at,
            updated_at=medicine.updated_at,
        )
