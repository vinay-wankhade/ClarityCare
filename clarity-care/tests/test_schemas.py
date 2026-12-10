"""Unit tests for schemas.py – Pydantic model validation."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from backend.app.schemas import (
    MedicationItem,
    MedicationsBlock,
    WarningSigns,
    ExtractionResult,
    PlainLanguageResult,
    RecordCreateRequest,
    GuardrailWarning,
)


class TestMedicationItem:
    def test_valid_item(self):
        item = MedicationItem(
            name="Lasix",
            dose="40mg",
            route="by mouth (PO)",
            frequency="twice a day (BID)",
            notes="new medication",
        )
        assert item.name == "Lasix"
        assert item.dose == "40mg"

    def test_default_notes(self):
        item = MedicationItem(
            name="Aspirin", dose="81mg", route="PO", frequency="QD"
        )
        assert item.notes == ""


class TestMedicationsBlock:
    def test_empty_block(self):
        block = MedicationsBlock()
        assert block.start_or_changed == []
        assert block.continue_meds == []
        assert block.hold_or_stop == []

    def test_populated_block(self):
        block = MedicationsBlock(
            start_or_changed=[
                MedicationItem(name="Lasix", dose="40mg", route="PO", frequency="BID")
            ],
            hold_or_stop=[
                MedicationItem(name="Amlodipine", dose="5mg", route="PO", frequency="QD")
            ],
        )
        assert len(block.start_or_changed) == 1
        assert len(block.hold_or_stop) == 1


class TestExtractionResult:
    def test_defaults(self):
        result = ExtractionResult()
        assert result.diagnosis_summary == ""
        assert result.daily_care == []
        assert result.verification_audit == []

    def test_full_result(self):
        result = ExtractionResult(
            diagnosis_summary="CHF exacerbation",
            daily_care=["Weigh daily", "Fluid restriction 1.5L"],
            appointments_and_labs=["Cardiology in 5-7 days"],
            warning_signs=WarningSigns(
                call_doctor=["Weight gain >3lbs"],
                emergency_room=["Chest pain"],
            ),
        )
        assert result.diagnosis_summary == "CHF exacerbation"
        assert len(result.daily_care) == 2
        assert len(result.warning_signs.emergency_room) == 1


class TestRecordCreateRequest:
    def test_valid_request(self):
        req = RecordCreateRequest(
            patient_ref="PT-001",
            raw_note="This is a sample discharge note with enough characters.",
        )
        assert req.patient_ref == "PT-001"

    def test_empty_patient_ref(self):
        with pytest.raises(Exception):
            RecordCreateRequest(patient_ref="", raw_note="A valid discharge note here.")

    def test_short_note(self):
        with pytest.raises(Exception):
            RecordCreateRequest(patient_ref="PT-001", raw_note="Short")


class TestGuardrailWarning:
    def test_empty_warning(self):
        w = GuardrailWarning()
        assert w.missing_values == []
        assert w.message == ""

    def test_with_missing(self):
        w = GuardrailWarning(
            missing_values=["40mg", "20mEq"],
            message="2 values missing",
        )
        assert len(w.missing_values) == 2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
