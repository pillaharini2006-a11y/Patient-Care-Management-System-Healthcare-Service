"""Integration tests for OCR API endpoints."""

import io
import uuid as uuid_pkg
from unittest.mock import MagicMock
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.enums import UserRole
from app.models.user import User
from app.api.v1.deps import get_user_repository
from app.core.security import create_access_token


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def auth_headers():
    user = User(
        full_name="Test User",
        username="ocruser",
        email="ocruser@example.com",
        hashed_password="password",
        role=UserRole.patient,
        is_active=True,
    )
    user.id = 1
    user.uuid = uuid_pkg.uuid4()
    
    user_repo = MagicMock()
    user_repo.get_by_id.return_value = user
    app.dependency_overrides[get_user_repository] = lambda: user_repo

    token = create_access_token(user_id=1, role=UserRole.patient.value)
    return {"Authorization": f"Bearer {token}"}


def test_ocr_status_endpoint(client, auth_headers):
    response = client.get("/api/v1/ocr/status", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert "engine" in data


def test_ocr_scan_endpoint(client, auth_headers):
    file_content = b"fake_image_bytes"
    files = {"file": ("test.jpg", io.BytesIO(file_content), "image/jpeg")}
    response = client.post("/api/v1/ocr/scan", headers=auth_headers, files=files)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert "total_words" in data
    assert "full_text" in data
    assert "word_boxes" in data


def test_ocr_parse_prescription_endpoint(client, auth_headers):
    file_content = b"fake_prescription_bytes"
    files = {"file": ("rx.jpg", io.BytesIO(file_content), "image/jpeg")}
    response = client.post("/api/v1/ocr/parse-prescription", headers=auth_headers, files=files)
    assert response.status_code == 200
    data = response.json()
    assert "medicines" in data
    assert len(data["medicines"]) > 0


def test_ocr_parse_lab_report_endpoint(client, auth_headers):
    file_content = b"fake_lab_report_bytes"
    files = {"file": ("report.jpg", io.BytesIO(file_content), "image/jpeg")}
    response = client.post("/api/v1/ocr/parse-lab-report", headers=auth_headers, files=files)
    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    assert len(data["items"]) > 0
