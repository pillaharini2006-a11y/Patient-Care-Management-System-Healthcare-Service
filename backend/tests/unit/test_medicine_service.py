from __future__ import annotations

import uuid as uuid_pkg
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.models.enums import UserRole
from app.models.medicine import Medicine
from app.models.user import User
from app.schemas.medicine import MedicineCreateRequest, MedicineUpdateRequest
from app.services.medicine_service import MedicineService


def _user(*, id: int, role: UserRole) -> User:
    u = User(full_name="Test", username=f"u{id}", email=f"u{id}@x.com", hashed_password="x", role=role, is_active=True)
    u.id = id
    u.uuid = uuid_pkg.uuid4()
    return u


@pytest.fixture
def repo() -> MagicMock:
    m = MagicMock()

    def _fake_create(instance):
        instance.id = 100
        instance.uuid = uuid_pkg.uuid4()
        return instance

    m.create.side_effect = _fake_create
    return m


@pytest.fixture
def service(repo: MagicMock) -> MedicineService:
    return MedicineService(medicine_repository=repo)


class TestMedicineService:
    def test_admin_can_create_medicine(self, service, repo) -> None:
        admin_user = _user(id=1, role=UserRole.admin)
        payload = MedicineCreateRequest(
            name="Amoxicillin",
            category="Capsule",
            price=15.50,
            stock_quantity=100,
            manufacturer="PharmaCorp",
            dosage_strength="500mg",
            description="Antibiotic",
        )
        med = service.create_medicine(payload, current_user=admin_user)
        assert med.name == "Amoxicillin"
        assert med.price == 15.50
        assert repo.create.called

    def test_doctor_cannot_create_medicine(self, service) -> None:
        doctor_user = _user(id=2, role=UserRole.doctor)
        payload = MedicineCreateRequest(name="Paracetamol", category="Tablet", price=5.0, stock_quantity=20)
        with pytest.raises(PermissionDeniedError):
            service.create_medicine(payload, current_user=doctor_user)

    def test_patient_cannot_create_medicine(self, service) -> None:
        patient_user = _user(id=3, role=UserRole.patient)
        payload = MedicineCreateRequest(name="Paracetamol", category="Tablet", price=5.0, stock_quantity=20)
        with pytest.raises(PermissionDeniedError):
            service.create_medicine(payload, current_user=patient_user)

    def test_admin_can_update_medicine(self, service, repo) -> None:
        admin_user = _user(id=1, role=UserRole.admin)
        med_uuid = uuid_pkg.uuid4()
        med_obj = Medicine(
            name="Old Name",
            category="General",
            price=10.0,
            stock_quantity=10,
            is_available=True,
        )
        med_obj.id = 1
        med_obj.uuid = med_uuid
        repo.get_by_uuid.return_value = med_obj

        payload = MedicineUpdateRequest(name="New Name", price=12.0)
        updated = service.update_medicine(med_uuid, payload, current_user=admin_user)
        assert updated.name == "New Name"
        assert updated.price == 12.0

    def test_doctor_cannot_update_medicine(self, service) -> None:
        doctor_user = _user(id=2, role=UserRole.doctor)
        med_uuid = uuid_pkg.uuid4()
        payload = MedicineUpdateRequest(name="New Name")
        with pytest.raises(PermissionDeniedError):
            service.update_medicine(med_uuid, payload, current_user=doctor_user)

    def test_admin_can_delete_medicine(self, service, repo) -> None:
        admin_user = _user(id=1, role=UserRole.admin)
        med_uuid = uuid_pkg.uuid4()
        med_obj = Medicine(name="Test", category="General", price=1.0, stock_quantity=1, is_available=True)
        repo.get_by_uuid.return_value = med_obj

        service.delete_medicine(med_uuid, current_user=admin_user)
        assert repo.delete.called

    def test_doctor_cannot_delete_medicine(self, service) -> None:
        doctor_user = _user(id=2, role=UserRole.doctor)
        med_uuid = uuid_pkg.uuid4()
        with pytest.raises(PermissionDeniedError):
            service.delete_medicine(med_uuid, current_user=doctor_user)
