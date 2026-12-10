"""Integration tests for the FastAPI API endpoints."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from tests.conftest import (
    SAMPLE_RAW_NOTE,
    make_sample_extraction,
    make_sample_plain_language,
)


# ── Helpers ──────────────────────────────────────────────────


@pytest.fixture
def client(patched_db, monkeypatch):
    """Create a TestClient with mocked settings and a temp database."""
    mock_settings = MagicMock()
    mock_settings.gemini_api_key = "test-fake-api-key"
    mock_settings.gemini_model = "gemini-2.0-flash"
    mock_settings.sqlite_path = patched_db

    monkeypatch.setattr("backend.app.main.get_settings", lambda: mock_settings)

    from backend.app.main import app
    return TestClient(app)


@pytest.fixture
def client_with_mock_llm(client, monkeypatch):
    """TestClient with both DB and LLM mocked."""
    extraction = make_sample_extraction()
    plain = make_sample_plain_language()

    with patch("backend.app.main.run_pipeline", new_callable=AsyncMock) as mock:
        mock.return_value = (extraction, plain)
        yield client, mock


def _create_record(client_with_mock_llm) -> dict:
    """Helper to create a record and return the response dict."""
    client, _ = client_with_mock_llm
    response = client.post(
        "/api/records",
        json={"patient_ref": "PT-001", "raw_note": SAMPLE_RAW_NOTE},
    )
    assert response.status_code == 200
    return response.json()


# ── POST /api/records ────────────────────────────────────────


class TestCreateRecord:
    def test_success(self, client_with_mock_llm):
        client, mock = client_with_mock_llm
        response = client.post(
            "/api/records",
            json={"patient_ref": "PT-001", "raw_note": SAMPLE_RAW_NOTE},
        )
        assert response.status_code == 200

        data = response.json()
        assert data["patient_ref"] == "PT-001"
        assert data["status"] == "needs_review"
        assert data["extraction"] is not None
        assert data["plain_language"] is not None
        assert isinstance(data["audit"], list)
        assert len(data["audit"]) > 0

    def test_llm_pipeline_called(self, client_with_mock_llm):
        client, mock = client_with_mock_llm
        client.post(
            "/api/records",
            json={"patient_ref": "PT-001", "raw_note": SAMPLE_RAW_NOTE},
        )
        mock.assert_called_once_with(SAMPLE_RAW_NOTE)

    def test_short_note_rejected(self, client_with_mock_llm):
        client, _ = client_with_mock_llm
        response = client.post(
            "/api/records",
            json={"patient_ref": "PT-001", "raw_note": "Short"},
        )
        assert response.status_code == 422  # Validation error

    def test_empty_patient_ref_rejected(self, client_with_mock_llm):
        client, _ = client_with_mock_llm
        response = client.post(
            "/api/records",
            json={"patient_ref": "", "raw_note": SAMPLE_RAW_NOTE},
        )
        assert response.status_code == 422

    def test_missing_body(self, client_with_mock_llm):
        client, _ = client_with_mock_llm
        response = client.post("/api/records")
        assert response.status_code == 422

    def test_extraction_has_medications(self, client_with_mock_llm):
        data = _create_record(client_with_mock_llm)
        meds = data["extraction"]["medications"]
        assert len(meds["start_or_changed"]) > 0
        assert len(meds["hold_or_stop"]) > 0

    def test_llm_error_returns_500(self, client, monkeypatch):
        with patch("backend.app.main.run_pipeline", new_callable=AsyncMock) as mock:
            mock.side_effect = RuntimeError("Gemini API error")
            response = client.post(
                "/api/records",
                json={"patient_ref": "PT-001", "raw_note": SAMPLE_RAW_NOTE},
            )
            assert response.status_code == 500
            assert "AI pipeline error" in response.json()["detail"]


# ── GET /api/records/{record_id} ─────────────────────────────


class TestGetRecord:
    def test_success(self, client_with_mock_llm):
        created = _create_record(client_with_mock_llm)
        client, _ = client_with_mock_llm

        response = client.get(f"/api/records/{created['id']}")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == created["id"]
        assert data["patient_ref"] == "PT-001"
        assert data["status"] == "needs_review"

    def test_not_found(self, client_with_mock_llm):
        client, _ = client_with_mock_llm
        response = client.get("/api/records/9999")
        assert response.status_code == 404


# ── GET /api/records/{record_id}/audit ────────────────────────


class TestGetAuditItems:
    def test_returns_items(self, client_with_mock_llm):
        created = _create_record(client_with_mock_llm)
        client, _ = client_with_mock_llm

        response = client.get(f"/api/records/{created['id']}/audit")
        assert response.status_code == 200
        items = response.json()
        assert isinstance(items, list)
        assert len(items) > 0
        assert "source_entity" in items[0]
        assert "mapped_output" in items[0]
        assert "is_verified" in items[0]

    def test_not_found(self, client_with_mock_llm):
        client, _ = client_with_mock_llm
        response = client.get("/api/records/9999/audit")
        assert response.status_code == 404


# ── PATCH /api/audit/{item_id} ───────────────────────────────


class TestVerifyAuditItem:
    def test_toggle_verified(self, client_with_mock_llm):
        created = _create_record(client_with_mock_llm)
        client, _ = client_with_mock_llm

        # Get audit items
        audits = client.get(f"/api/records/{created['id']}/audit").json()
        item_id = audits[0]["id"]

        # Verify
        response = client.patch(f"/api/audit/{item_id}")
        assert response.status_code == 200
        assert response.json()["is_verified"] is True

        # Toggle back
        response = client.patch(f"/api/audit/{item_id}")
        assert response.status_code == 200
        assert response.json()["is_verified"] is False

    def test_not_found(self, client_with_mock_llm):
        client, _ = client_with_mock_llm
        response = client.patch("/api/audit/9999")
        assert response.status_code == 404


# ── POST /api/records/{record_id}/verify ─────────────────────


class TestVerifyRecord:
    def test_verify_after_checking_hold_stop(self, client_with_mock_llm):
        created = _create_record(client_with_mock_llm)
        client, _ = client_with_mock_llm
        record_id = created["id"]

        # Get audit items and verify all hold/stop items
        audits = client.get(f"/api/records/{record_id}/audit").json()
        for item in audits:
            # Verify all items to be safe (some may be hold/stop related)
            client.patch(f"/api/audit/{item['id']}")

        # Verify the record
        response = client.post(f"/api/records/{record_id}/verify")
        assert response.status_code == 200
        assert response.json()["status"] == "verified"

    def test_verify_without_checking_fails(self, client_with_mock_llm):
        """Cannot verify if hold/stop items not checked."""
        created = _create_record(client_with_mock_llm)
        client, _ = client_with_mock_llm

        response = client.post(f"/api/records/{created['id']}/verify")
        assert response.status_code == 400

    def test_not_found(self, client_with_mock_llm):
        client, _ = client_with_mock_llm
        response = client.post("/api/records/9999/verify")
        assert response.status_code == 404

    def test_verify_pending_record_fails(self, client, monkeypatch):
        """Cannot verify a record with 'pending' status."""
        from backend.app import db as db_module
        record_id = db_module.insert_record("PT-001", "Some note text here.")

        response = client.post(f"/api/records/{record_id}/verify")
        assert response.status_code == 400


# ── GET /api/records/{record_id}/export ──────────────────────


class TestExportPdf:
    def test_export_verified_record(self, client_with_mock_llm):
        created = _create_record(client_with_mock_llm)
        client, _ = client_with_mock_llm
        record_id = created["id"]

        # Verify all audit items then verify record
        audits = client.get(f"/api/records/{record_id}/audit").json()
        for item in audits:
            client.patch(f"/api/audit/{item['id']}")

        client.post(f"/api/records/{record_id}/verify")

        # Export
        response = client.get(f"/api/records/{record_id}/export")
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/pdf"
        assert b"%PDF-" in response.content[:10]

    def test_export_unverified_fails(self, client_with_mock_llm):
        created = _create_record(client_with_mock_llm)
        client, _ = client_with_mock_llm

        response = client.get(f"/api/records/{created['id']}/export")
        assert response.status_code == 400

    def test_export_not_found(self, client_with_mock_llm):
        client, _ = client_with_mock_llm
        response = client.get("/api/records/9999/export")
        assert response.status_code == 404

    def test_content_disposition_header(self, client_with_mock_llm):
        created = _create_record(client_with_mock_llm)
        client, _ = client_with_mock_llm
        record_id = created["id"]

        # Verify all audit items then verify record
        audits = client.get(f"/api/records/{record_id}/audit").json()
        for item in audits:
            client.patch(f"/api/audit/{item['id']}")
        client.post(f"/api/records/{record_id}/verify")

        response = client.get(f"/api/records/{record_id}/export")
        assert "content-disposition" in response.headers
        assert f"clarity_care_{record_id}.pdf" in response.headers["content-disposition"]


# ── GET / (Frontend) ─────────────────────────────────────────


class TestServeIndex:
    def test_serves_html(self, client_with_mock_llm):
        client, _ = client_with_mock_llm
        response = client.get("/")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "Clarity Care" in response.text


# ── Full Workflow ────────────────────────────────────────────


class TestFullWorkflow:
    """End-to-end workflow: create → audit → verify → export."""

    def test_complete_flow(self, client_with_mock_llm):
        client, _ = client_with_mock_llm

        # 1. Create record
        create_resp = client.post(
            "/api/records",
            json={"patient_ref": "PT-E2E-001", "raw_note": SAMPLE_RAW_NOTE},
        )
        assert create_resp.status_code == 200
        record = create_resp.json()
        record_id = record["id"]
        assert record["status"] == "needs_review"

        # 2. Get audit items
        audit_resp = client.get(f"/api/records/{record_id}/audit")
        assert audit_resp.status_code == 200
        audits = audit_resp.json()
        assert len(audits) > 0

        # 3. Verify all audit items
        for item in audits:
            toggle_resp = client.patch(f"/api/audit/{item['id']}")
            assert toggle_resp.status_code == 200
            assert toggle_resp.json()["is_verified"] is True

        # 4. Verify the record
        verify_resp = client.post(f"/api/records/{record_id}/verify")
        assert verify_resp.status_code == 200
        assert verify_resp.json()["status"] == "verified"

        # 5. Export PDF
        export_resp = client.get(f"/api/records/{record_id}/export")
        assert export_resp.status_code == 200
        assert export_resp.headers["content-type"] == "application/pdf"
        assert export_resp.content[:5] == b"%PDF-"

        # 6. Verify status updated to exported
        get_resp = client.get(f"/api/records/{record_id}")
        assert get_resp.status_code == 200
        assert get_resp.json()["status"] == "exported"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

