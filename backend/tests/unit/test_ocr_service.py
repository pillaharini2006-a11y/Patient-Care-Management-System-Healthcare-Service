"""Unit tests for OCRService."""

import pytest
from app.services.ocr_service import OCRService
from app.schemas.ocr import OCRScanResponse, ParsedPrescriptionResponse, ParsedLabReportResponse


@pytest.fixture
def ocr_service():
    return OCRService()


def test_ocr_service_scan_empty(ocr_service):
    res = ocr_service.scan_image(b"")
    assert isinstance(res, OCRScanResponse)
    assert res.status == "success"
    assert res.total_words == 0
    assert res.full_text == ""


def test_ocr_service_scan_sample(ocr_service):
    dummy_bytes = b"fake_image_content"
    res = ocr_service.scan_image(dummy_bytes)
    assert isinstance(res, OCRScanResponse)
    assert res.status == "success"
    assert res.total_words > 0
    assert len(res.word_boxes) > 0
    assert res.processing_time_ms >= 0


def test_ocr_service_parse_prescription(ocr_service):
    dummy_bytes = b"fake_prescription_content"
    res = ocr_service.parse_prescription(dummy_bytes)
    assert isinstance(res, ParsedPrescriptionResponse)
    assert res.doctor_name is not None
    assert len(res.medicines) > 0
    assert res.medicines[0].medicine_name != ""


def test_ocr_service_parse_lab_report(ocr_service):
    dummy_bytes = b"fake_lab_report_content"
    res = ocr_service.parse_lab_report(dummy_bytes)
    assert isinstance(res, ParsedLabReportResponse)
    assert res.lab_name is not None
    assert len(res.items) > 0
    assert res.items[0].test_name != ""
