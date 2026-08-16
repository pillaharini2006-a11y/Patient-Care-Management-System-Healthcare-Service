"""Practical frontend tests: the pure-logic pieces of the API client and
login form that don't require a running Streamlit session or a live
backend (see docs/FRONTEND_DESIGN.md for what "practical" means here —
full Streamlit `AppTest` simulation of multipage navigation is out of
scope for now).

`extract_error_message` and the enum-mapping dicts are both real
contracts with the backend (`app/core/exceptions.py`'s error envelope,
and `app/models/enums.py`'s `GenderType`/`BloodGroupType` values) that
are easy to silently break during UI changes — these tests catch that.
"""

from __future__ import annotations

from login import BLOOD_GROUP_OPTIONS, GENDER_OPTIONS
from pages.patient import _GENDER_LABELS_BY_VALUE
from utils.api import extract_error_message


class TestExtractErrorMessage:
    def test_reads_the_message_from_the_backends_error_envelope(self) -> None:
        payload = {"error": {"code": "NOT_FOUND", "message": "User not found", "request_id": "abc"}}
        assert extract_error_message(payload) == "User not found"

    def test_reads_detail_string_from_fastapi_exception(self) -> None:
        assert extract_error_message({"detail": "some detail error"}) == "some detail error"

    def test_falls_back_for_an_empty_payload(self) -> None:
        assert extract_error_message({}) == "An unexpected error occurred."


class TestSignupEnumMappings:
    """These must match backend/app/models/enums.py's GenderType/BloodGroupType
    values exactly, or registration silently 422s on a mismatched value."""

    def test_gender_options_map_to_the_backends_enum_values(self) -> None:
        assert set(GENDER_OPTIONS.values()) == {"male", "female", "other", "prefer_not_to_say"}

    def test_blood_group_options_match_the_backends_enum_values(self) -> None:
        assert set(BLOOD_GROUP_OPTIONS) == {"unknown", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}


class TestPatientProfileGenderLabelLookup:
    """pages/patient.py inverts GENDER_OPTIONS to pre-select the edit form's
    selectbox from a profile's backend value — every backend value must
    round-trip back to a label, or the profile page crashes with a KeyError
    for any patient whose gender isn't the first option."""

    def test_every_backend_gender_value_has_a_label(self) -> None:
        assert set(_GENDER_LABELS_BY_VALUE.keys()) == set(GENDER_OPTIONS.values())

    def test_labels_round_trip_back_to_the_same_backend_value(self) -> None:
        for label, value in GENDER_OPTIONS.items():
            assert GENDER_OPTIONS[_GENDER_LABELS_BY_VALUE[value]] == value


class TestRxItemPayload:
    def test_rx_item_payload_formatting(self) -> None:
        from pages.doctor import _rx_item_payload

        data = {
            "medicine_name": "Paracetamol",
            "dosage": "500mg",
            "frequency": "2x daily",
            "duration_days": 5,
            "timing": "Morning, Evening",
            "instructions": "Take with water",
        }
        res = _rx_item_payload(data)
        assert res == {
            "medicine_name": "Paracetamol",
            "dosage": "500mg",
            "frequency": "2x daily",
            "duration_days": 5,
            "timing": "Morning, Evening",
            "instructions": "Take with water",
        }

    def test_rx_item_payload_empty_optional_fields(self) -> None:
        from pages.doctor import _rx_item_payload

        data = {
            "medicine_name": "Paracetamol",
            "dosage": "500mg",
            "frequency": "2x daily",
            "duration_days": 0,
            "timing": "",
            "instructions": "",
        }
        res = _rx_item_payload(data)
        assert res == {
            "medicine_name": "Paracetamol",
            "dosage": "500mg",
            "frequency": "2x daily",
            "duration_days": None,
            "timing": None,
            "instructions": None,
        }


class TestOcrApiHelpers:
    def test_ocr_functions_are_defined_and_callable(self) -> None:
        from utils.api import ocr_get_status, ocr_parse_lab_report, ocr_parse_prescription, ocr_scan_image

        assert callable(ocr_get_status)
        assert callable(ocr_parse_lab_report)
        assert callable(ocr_parse_prescription)
        assert callable(ocr_scan_image)
