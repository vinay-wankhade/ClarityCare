"""Unit tests for llm.py – two-pass Gemini pipeline and retry logic."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from backend.app import llm
from backend.app.schemas import ExtractionResult, PlainLanguageResult


def _pass1_payload() -> dict:
    return {
        "diagnosis_summary": "CHF exacerbation",
        "medications": {
            "start_or_changed": [
                {
                    "name": "Lasix",
                    "dose": "40mg",
                    "route": "by mouth (PO)",
                    "frequency": "twice a day (BID)",
                    "notes": "new",
                }
            ],
            "continue": [
                {
                    "name": "Lisinopril",
                    "dose": "10mg",
                    "route": "by mouth (PO)",
                    "frequency": "once a day (QD)",
                    "notes": "",
                }
            ],
            "hold_or_stop": [],
        },
        "daily_care": ["Fluid restriction 1.5L/day"],
        "appointments_and_labs": ["Cardiology in 5-7 days"],
        "warning_signs": {
            "call_doctor": ["Weight gain >3lbs"],
            "emergency_room": ["Chest pain"],
        },
        "verification_audit": [
            {"source_entity": "Lasix 40mg PO BID", "mapped_output": "Lasix 40mg by mouth (PO) twice a day (BID)"}
        ],
    }


def _pass2_payload() -> dict:
    return {
        "diagnosis_summary": "Your heart was holding extra fluid.",
        "medications": {
            "start_or_changed": [
                {
                    "name": "Lasix",
                    "dose": "40mg",
                    "route": "by mouth (PO)",
                    "frequency": "twice a day (BID)",
                    "notes": "Water pill",
                }
            ],
            "continue": [],
            "hold_or_stop": [],
        },
        "daily_care": ["Drink no more than 1.5L of fluid each day."],
        "appointments_and_labs": ["See your heart doctor in 5-7 days."],
        "warning_signs": {
            "call_doctor": ["Gain more than 3lbs"],
            "emergency_room": ["Chest pain"],
        },
    }


class TestSchemas:
    def test_extraction_schema_required_fields(self):
        schema = llm._extraction_schema()
        assert "verification_audit" in schema["required"]
        assert "continue" in schema["properties"]["medications"]["properties"]

    def test_plain_language_schema_required_fields(self):
        schema = llm._plain_language_schema()
        assert "verification_audit" not in schema["properties"]
        assert "medications" in schema["required"]


class TestRunPass1:
    @pytest.mark.asyncio
    async def test_success_maps_continue_alias(self, monkeypatch):
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = SimpleNamespace(
            text=json.dumps(_pass1_payload())
        )
        monkeypatch.setattr(llm, "_get_client", lambda: mock_client)

        result = await llm.run_pass1("Start Lasix 40mg PO BID")
        assert isinstance(result, ExtractionResult)
        assert len(result.medications.start_or_changed) == 1
        assert len(result.medications.continue_meds) == 1
        assert result.medications.continue_meds[0].name == "Lisinopril"

    @pytest.mark.asyncio
    async def test_retries_transient_failure_and_succeeds(self, monkeypatch):
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [
            RuntimeError("temporary 503"),
            SimpleNamespace(text=json.dumps(_pass1_payload())),
        ]
        monkeypatch.setattr(llm, "_get_client", lambda: mock_client)
        monkeypatch.setattr(llm.asyncio, "sleep", AsyncMock())

        result = await llm.run_pass1("Start Lasix 40mg PO BID")
        assert isinstance(result, ExtractionResult)
        assert mock_client.models.generate_content.call_count == 2

    @pytest.mark.asyncio
    async def test_raises_after_max_retries(self, monkeypatch):
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = RuntimeError("persistent outage")
        monkeypatch.setattr(llm, "_get_client", lambda: mock_client)
        monkeypatch.setattr(llm.asyncio, "sleep", AsyncMock())

        with pytest.raises(RuntimeError, match="Pass 1 failed after 3 attempts"):
            await llm.run_pass1("Start Lasix 40mg PO BID")
        assert mock_client.models.generate_content.call_count == 3


class TestRunPass2:
    @pytest.mark.asyncio
    async def test_success(self, monkeypatch, sample_extraction):
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = SimpleNamespace(
            text=json.dumps(_pass2_payload())
        )
        monkeypatch.setattr(llm, "_get_client", lambda: mock_client)

        result = await llm.run_pass2(sample_extraction)
        assert isinstance(result, PlainLanguageResult)
        assert "extra fluid" in result.diagnosis_summary

    @pytest.mark.asyncio
    async def test_retries_and_fails_after_max_attempts(self, monkeypatch, sample_extraction):
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = ValueError("bad json")
        monkeypatch.setattr(llm, "_get_client", lambda: mock_client)
        monkeypatch.setattr(llm.asyncio, "sleep", AsyncMock())

        with pytest.raises(RuntimeError, match="Pass 2 failed after 3 attempts"):
            await llm.run_pass2(sample_extraction)
        assert mock_client.models.generate_content.call_count == 3


class TestRunPipeline:
    @pytest.mark.asyncio
    async def test_runs_both_passes(self, monkeypatch):
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = [
            SimpleNamespace(text=json.dumps(_pass1_payload())),
            SimpleNamespace(text=json.dumps(_pass2_payload())),
        ]
        monkeypatch.setattr(llm, "_get_client", lambda: mock_client)

        extraction, plain = await llm.run_pipeline("Start Lasix 40mg PO BID")
        assert isinstance(extraction, ExtractionResult)
        assert isinstance(plain, PlainLanguageResult)
        assert mock_client.models.generate_content.call_count == 2

