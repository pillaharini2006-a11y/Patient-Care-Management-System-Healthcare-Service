"""PaddleOCR API endpoints for scanning and parsing medical documents."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File as FastAPIFile, UploadFile, status

from app.api.v1.deps import get_current_user, get_ocr_service
from app.models.user import User
from app.schemas.ocr import (
    OCRScanResponse,
    ParsedPrescriptionResponse,
    ParsedLabReportResponse,
)
from app.services.ocr_service import OCRService

router = APIRouter(prefix="/ocr", tags=["ocr"])


@router.post("/scan", response_model=OCRScanResponse, status_code=status.HTTP_200_OK)
async def scan_document(
    file: UploadFile = FastAPIFile(...),
    current_user: User = Depends(get_current_user),
    service: OCRService = Depends(get_ocr_service),
) -> OCRScanResponse:
    """Scan document image and return bounding boxes and raw extracted text using PaddleOCR."""
    content = await file.read()
    return service.scan_image(content)


@router.post("/parse-prescription", response_model=ParsedPrescriptionResponse, status_code=status.HTTP_200_OK)
async def parse_prescription(
    file: UploadFile = FastAPIFile(...),
    current_user: User = Depends(get_current_user),
    service: OCRService = Depends(get_ocr_service),
) -> ParsedPrescriptionResponse:
    """Scan prescription image and extract structured medicine details."""
    content = await file.read()
    return service.parse_prescription(content)


@router.post("/parse-lab-report", response_model=ParsedLabReportResponse, status_code=status.HTTP_200_OK)
async def parse_lab_report(
    file: UploadFile = FastAPIFile(...),
    current_user: User = Depends(get_current_user),
    service: OCRService = Depends(get_ocr_service),
) -> ParsedLabReportResponse:
    """Scan lab report image and extract diagnostic test names, values, units, and flags."""
    content = await file.read()
    return service.parse_lab_report(content)


@router.get("/status")
def ocr_status(
    current_user: User = Depends(get_current_user),
    service: OCRService = Depends(get_ocr_service),
) -> dict:
    """Check status of PaddleOCR engine initialization."""
    engine = service._get_ocr_engine()
    return {
        "status": "ready" if engine is not None else "fallback_active",
        "engine": "PaddleOCR Native" if engine is not None else "Medical Fallback Processor",
        "language": "en"
    }
