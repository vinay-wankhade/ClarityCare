"""Shared test fixtures for Clarity Care test suite."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Ensure backend package is importable
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.schemas import (
    AuditItem,
    ExtractionResult,
    MedicationItem,
    MedicationsBlock,
    PlainLanguageResult,
    WarningSigns,
)


# ── Sample Data ──────────────────────────────────────────────


SAMPLE_RAW_NOTE = """\
Pt: 64yo M w/ PMH HTN, DM2, CKD3, admitted for CHF exacerbation.

Dx: Acute decompensated CHF (EF 35%). Volume overload, BNP 1840.

MEDS:
- START Furosemide (Lasix) 40mg PO BID — new for fluid management
- START KCl 20mEq PO daily — to replace potassium lost with diuretic
- CHANGE Metoprolol succinate 50mg PO QD (was 25mg) — uptitrated for rate control
- CONTINUE Lisinopril 10mg PO QD
- CONTINUE Atorvastatin 40mg PO QHS
- CONTINUE Metformin 1000mg PO BID
- HOLD Amlodipine 5mg — hold until f/u with cardiology, BP currently well-controlled

DAILY CARE:
- Weigh yourself every morning before eating, same scale
- Fluid restriction: 1.5L/day maximum
- Low sodium diet: <2g Na/day

FOLLOW-UP:
- Cardiology f/u in 5-7 days
- PCP visit within 2 weeks
- BMP + BNP labs in 3 days

WARNING SIGNS:
Call doctor if: weight gain >3lbs in 1 day or >5lbs in 1 week
ER immediately if: SOB at rest, CP, HR >120 bpm or <50 bpm"""


def make_sample_extraction() -> ExtractionResult:
    """Build a realistic ExtractionResult for tests."""
    return ExtractionResult(
        diagnosis_summary="Acute decompensated CHF (EF 35%)",
        medications=MedicationsBlock(
            start_or_changed=[
                MedicationItem(
                    name="Furosemide (Lasix)",
                    dose="40mg",
                    route="by mouth (PO)",
                    frequency="twice a day (BID)",
                    notes="new for fluid management",
                ),
                MedicationItem(
                    name="KCl",
                    dose="20mEq",
                    route="by mouth (PO)",
                    frequency="once a day (QD)",
                    notes="to replace potassium lost with diuretic",
                ),
                MedicationItem(
                    name="Metoprolol succinate",
                    dose="50mg",
                    route="by mouth (PO)",
                    frequency="once a day (QD)",
                    notes="uptitrated for rate control (was 25mg)",
                ),
            ],
            continue_meds=[
                MedicationItem(name="Lisinopril", dose="10mg", route="by mouth (PO)", frequency="once a day (QD)"),
                MedicationItem(name="Atorvastatin", dose="40mg", route="by mouth (PO)", frequency="at bedtime (QHS)"),
                MedicationItem(name="Metformin", dose="1000mg", route="by mouth (PO)", frequency="twice a day (BID)"),
            ],
            hold_or_stop=[
                MedicationItem(
                    name="Amlodipine",
                    dose="5mg",
                    route="by mouth (PO)",
                    frequency="once a day (QD)",
                    notes="hold until follow-up with cardiology",
                ),
            ],
        ),
        daily_care=[
            "Weigh yourself every morning before eating, same scale",
            "Fluid restriction: 1.5L/day maximum",
            "Low sodium diet: less than 2g Na/day",
        ],
        appointments_and_labs=[
            "Cardiology follow-up in 5-7 days",
            "PCP visit within 2 weeks",
            "BMP + BNP labs in 3 days",
        ],
        warning_signs=WarningSigns(
            call_doctor=[
                "Weight gain more than 3lbs in 1 day or more than 5lbs in 1 week",
            ],
            emergency_room=[
                "Shortness of breath (SOB) at rest",
                "Chest pain (CP)",
                "Heart rate more than 120 bpm or less than 50 bpm",
            ],
        ),
        verification_audit=[
            AuditItem(source_entity="Furosemide 40mg PO BID", mapped_output="Furosemide (Lasix) 40mg by mouth (PO) twice a day (BID)"),
            AuditItem(source_entity="KCl 20mEq PO daily", mapped_output="KCl 20mEq by mouth (PO) once a day (QD)"),
            AuditItem(source_entity="Metoprolol 50mg PO QD", mapped_output="Metoprolol succinate 50mg by mouth (PO) once a day (QD)"),
            AuditItem(source_entity="Lisinopril 10mg PO QD", mapped_output="Lisinopril 10mg by mouth (PO) once a day (QD)"),
            AuditItem(source_entity="Amlodipine 5mg HOLD", mapped_output="Amlodipine 5mg — hold until follow-up"),
        ],
    )


def make_sample_plain_language() -> PlainLanguageResult:
    """Build a realistic PlainLanguageResult for tests."""
    return PlainLanguageResult(
        diagnosis_summary="You were in the hospital because your heart was not pumping as well as it should. This is called heart failure.",
        medications=MedicationsBlock(
            start_or_changed=[
                MedicationItem(
                    name="Furosemide (Lasix)",
                    dose="40mg",
                    route="by mouth (PO)",
                    frequency="twice a day (BID)",
                    notes="This is a new water pill to help remove extra fluid from your body.",
                ),
                MedicationItem(
                    name="KCl (Potassium)",
                    dose="20mEq",
                    route="by mouth (PO)",
                    frequency="once a day (QD)",
                    notes="This replaces potassium your body loses from the water pill.",
                ),
            ],
            continue_meds=[
                MedicationItem(name="Lisinopril", dose="10mg", route="by mouth (PO)", frequency="once a day (QD)"),
            ],
            hold_or_stop=[
                MedicationItem(
                    name="Amlodipine",
                    dose="5mg",
                    route="by mouth (PO)",
                    frequency="once a day (QD)",
                    notes="Do NOT take this medicine until your heart doctor says it is okay.",
                ),
            ],
        ),
        daily_care=[
            "Weigh yourself every morning before you eat, using the same scale.",
            "Do not drink more than 1.5 liters (about 6 cups) of fluid each day.",
        ],
        appointments_and_labs=[
            "See your heart doctor in 5 to 7 days — call to make an appointment.",
        ],
        warning_signs=WarningSigns(
            call_doctor=["You gain more than 3 pounds in one day"],
            emergency_room=["You feel very short of breath while resting"],
        ),
    )


# ── Database Fixtures ────────────────────────────────────────


@pytest.fixture
def temp_db(tmp_path):
    """Provide a fresh temporary SQLite database with schema applied.

    Yields the path string.  The DB and connection are cleaned up automatically.
    """
    db_path = tmp_path / "test_clarity_care.db"
    schema_path = Path(__file__).resolve().parents[1] / "db" / "schema.sql"

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(schema_path.read_text(encoding="utf-8"))
    conn.commit()
    conn.close()

    yield str(db_path)


@pytest.fixture
def patched_db(temp_db, monkeypatch):
    """Patch the db module to use a temporary database.

    Returns the temp_db path for reference.
    """
    import backend.app.db as db_module

    # Reset the cached connection
    db_module._conn = None

    # Patch settings to use our temp DB path
    mock_settings = MagicMock()
    mock_settings.sqlite_path = temp_db
    monkeypatch.setattr("backend.app.db.get_settings", lambda: mock_settings)

    yield temp_db

    # Clean up the connection
    if db_module._conn is not None:
        db_module._conn.close()
        db_module._conn = None


# ── LLM Mock Fixtures ───────────────────────────────────────


@pytest.fixture
def mock_pipeline():
    """Mock the LLM pipeline to return sample data without calling Gemini."""
    extraction = make_sample_extraction()
    plain = make_sample_plain_language()

    with patch("backend.app.main.run_pipeline", new_callable=AsyncMock) as mock:
        mock.return_value = (extraction, plain)
        yield mock


@pytest.fixture
def mock_settings(monkeypatch):
    """Provide mock settings with a fake API key."""
    mock = MagicMock()
    mock.gemini_api_key = "test-fake-api-key"
    mock.gemini_model = "gemini-2.0-flash"
    mock.sqlite_path = ""  # Will be overridden by patched_db
    monkeypatch.setattr("backend.app.main.get_settings", lambda: mock)
    return mock


# ── Sample Data Accessors ────────────────────────────────────


@pytest.fixture
def sample_extraction():
    return make_sample_extraction()


@pytest.fixture
def sample_plain_language():
    return make_sample_plain_language()


@pytest.fixture
def sample_raw_note():
    return SAMPLE_RAW_NOTE

