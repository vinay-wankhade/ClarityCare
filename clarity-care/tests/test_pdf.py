"""Tests for PDF generation (pdf.py)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from backend.app.pdf import generate_pdf


# ── Helpers ──────────────────────────────────────────────────


def _make_record(patient_ref: str = "PT-001") -> dict:
    """Build a minimal record dict matching what db.get_record returns."""
    return {
        "id": 1,
        "patient_ref": patient_ref,
        "raw_note": "Sample discharge note.",
        "status": "verified",
    }


def _make_instructions(
    meds: dict | None = None,
    care: list | None = None,
    alerts: dict | None = None,
    plain: dict | None = None,
) -> dict:
    """Build a minimal instructions dict matching DB output."""
    if meds is None:
        meds = {
            "start_or_changed": [
                {"name": "Furosemide", "dose": "40mg", "route": "PO", "frequency": "BID", "notes": "new"},
            ],
            "continue": [
                {"name": "Lisinopril", "dose": "10mg", "route": "PO", "frequency": "QD", "notes": ""},
            ],
            "hold_or_stop": [
                {"name": "Amlodipine", "dose": "5mg", "route": "PO", "frequency": "QD", "notes": "hold"},
            ],
        }
    if care is None:
        care = ["Weigh yourself every morning", "Fluid restriction: 1.5L/day"]
    if alerts is None:
        alerts = {
            "appointments_and_labs": ["Cardiology in 5-7 days", "PCP in 2 weeks"],
            "warning_signs": {
                "call_doctor": ["Weight gain >3lbs/day"],
                "emergency_room": ["Chest pain", "SOB at rest"],
            },
        }
    if plain is None:
        plain = {
            "diagnosis_summary": "Your heart is not pumping as well as it should.",
        }

    return {
        "medications_json": json.dumps(meds),
        "care_json": json.dumps(care),
        "alerts_json": json.dumps(alerts),
        "plain_language": json.dumps(plain),
    }


# ── Tests ────────────────────────────────────────────────────


class TestGeneratePdf:
    def test_returns_bytes(self):
        pdf_bytes = generate_pdf(_make_record(), _make_instructions())
        assert isinstance(pdf_bytes, bytes)
        assert len(pdf_bytes) > 0

    def test_pdf_header(self):
        """Valid PDFs start with %PDF."""
        pdf_bytes = generate_pdf(_make_record(), _make_instructions())
        assert pdf_bytes[:5] == b"%PDF-"

    def test_with_patient_ref(self):
        record = _make_record(patient_ref="PT-2024-0847")
        pdf_bytes = generate_pdf(record, _make_instructions())
        assert len(pdf_bytes) > 100

    def test_empty_medications(self):
        """Should handle records with no medications."""
        meds = {"start_or_changed": [], "continue": [], "hold_or_stop": []}
        instructions = _make_instructions(meds=meds)
        pdf_bytes = generate_pdf(_make_record(), instructions)
        assert pdf_bytes[:5] == b"%PDF-"

    def test_empty_care(self):
        instructions = _make_instructions(care=[])
        pdf_bytes = generate_pdf(_make_record(), instructions)
        assert pdf_bytes[:5] == b"%PDF-"

    def test_empty_alerts(self):
        alerts = {"appointments_and_labs": [], "warning_signs": {"call_doctor": [], "emergency_room": []}}
        instructions = _make_instructions(alerts=alerts)
        pdf_bytes = generate_pdf(_make_record(), instructions)
        assert pdf_bytes[:5] == b"%PDF-"

    def test_no_plain_language(self):
        """Should handle missing plain_language gracefully."""
        instructions = _make_instructions(plain={})
        pdf_bytes = generate_pdf(_make_record(), instructions)
        assert pdf_bytes[:5] == b"%PDF-"

    def test_many_medications(self):
        """Should handle a large number of medications."""
        meds = {
            "start_or_changed": [
                {"name": f"Med{i}", "dose": f"{i*10}mg", "route": "PO", "frequency": "QD", "notes": ""}
                for i in range(1, 11)
            ],
            "continue": [],
            "hold_or_stop": [],
        }
        instructions = _make_instructions(meds=meds)
        pdf_bytes = generate_pdf(_make_record(), instructions)
        assert pdf_bytes[:5] == b"%PDF-"

    def test_special_characters_in_content(self):
        """Should handle special characters without crashing."""
        meds = {
            "start_or_changed": [
                {
                    "name": "Drug & Co. <special>",
                    "dose": "40mg/mL",
                    "route": "IV (intravenous)",
                    "frequency": "Q8H",
                    "notes": "Monitor closely — important!",
                },
            ],
            "continue": [],
            "hold_or_stop": [],
        }
        instructions = _make_instructions(meds=meds)
        pdf_bytes = generate_pdf(_make_record(), instructions)
        assert pdf_bytes[:5] == b"%PDF-"

    def test_long_warning_signs(self):
        """Should handle lengthy warning sign text."""
        alerts = {
            "appointments_and_labs": [],
            "warning_signs": {
                "call_doctor": [
                    "If you gain more than 3 pounds in a single day or more than 5 pounds in one week, "
                    "this could mean your body is holding too much water.",
                    "If you notice increased swelling in your legs, ankles, or feet.",
                    "If you develop a new or worsening cough, especially at night.",
                ],
                "emergency_room": [
                    "If you feel short of breath while resting or your breathing gets worse.",
                    "If you have chest pain or pressure.",
                    "If you faint or feel like you might faint.",
                ],
            },
        }
        instructions = _make_instructions(alerts=alerts)
        pdf_bytes = generate_pdf(_make_record(), instructions)
        assert pdf_bytes[:5] == b"%PDF-"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

