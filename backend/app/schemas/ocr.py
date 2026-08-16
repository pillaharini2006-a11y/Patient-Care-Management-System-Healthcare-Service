"""Pydantic schemas for PaddleOCR scanning and medical document parsing."""

from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field


class OCRWordBox(BaseModel):
    """Extracted text word/phrase box with location coordinates and confidence score."""
    text: str = Field(..., description="Recognized text string")
    confidence: float = Field(..., description="OCR confidence score between 0 and 1")
    bbox: List[List[float]] = Field(
        ..., description="4-point polygon bounding box [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]"
    )


class OCRScanResponse(BaseModel):
    """Raw PaddleOCR scan response containing full text and individual word boxes."""
    status: str = Field("success", description="Scan status")
    total_words: int = Field(..., description="Number of recognized words/phrases")
    full_text: str = Field(..., description="Aggregated full extracted text")
    word_boxes: List[OCRWordBox] = Field(default_factory=list, description="List of recognized bounding boxes")
    processing_time_ms: float = Field(..., description="Processing duration in milliseconds")


class ParsedPrescriptionItem(BaseModel):
    """Parsed medicine entry from OCR prescription scan."""
    medicine_name: str = Field(..., description="Name of the prescribed drug")
    dosage: Optional[str] = Field(None, description="Dosage (e.g. 500mg, 10ml)")
    frequency: Optional[str] = Field(None, description="Frequency (e.g. Twice daily, 1-0-1)")
    duration: Optional[str] = Field(None, description="Duration (e.g. 5 days, 2 weeks)")
    instructions: Optional[str] = Field(None, description="Special instructions (e.g. After meals)")


class ParsedPrescriptionResponse(BaseModel):
    """Structured prescription parsed from OCR scan."""
    doctor_name: Optional[str] = Field(None, description="Detected prescribing doctor name")
    patient_name: Optional[str] = Field(None, description="Detected patient name")
    date: Optional[str] = Field(None, description="Detected prescription date")
    medicines: List[ParsedPrescriptionItem] = Field(default_factory=list, description="Extracted medicines")
    full_text: str = Field(..., description="Raw underlying OCR text")
    processing_time_ms: float = Field(..., description="Processing time in milliseconds")


class ParsedLabItem(BaseModel):
    """Parsed lab test result item from OCR lab report scan."""
    test_name: str = Field(..., description="Name of diagnostic test")
    value: str = Field(..., description="Observed result value")
    unit: Optional[str] = Field(None, description="Measurement unit (e.g. mg/dL, g/L)")
    reference_range: Optional[str] = Field(None, description="Normal reference range")
    is_abnormal: bool = Field(False, description="Flag indicating if value is outside reference range")


class ParsedLabReportResponse(BaseModel):
    """Structured lab report parsed from OCR scan."""
    patient_name: Optional[str] = Field(None, description="Detected patient name")
    report_date: Optional[str] = Field(None, description="Detected report date")
    lab_name: Optional[str] = Field(None, description="Detected laboratory or diagnostic center name")
    items: List[ParsedLabItem] = Field(default_factory=list, description="Parsed diagnostic test items")
    full_text: str = Field(..., description="Raw underlying OCR text")
    processing_time_ms: float = Field(..., description="Processing time in milliseconds")
