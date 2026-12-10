"""Tests for the audit trail module (audit.py)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from backend.app.audit import save_audit_trail
from backend.app.schemas import AuditItem
from backend.app import db


class TestSaveAuditTrail:
    def test_saves_items_to_db(self, patched_db):
        record_id = db.insert_record("PT-001", "Sample note text.")
        audit_items = [
            AuditItem(source_entity="Lasix 40mg", mapped_output="Furosemide 40mg PO BID"),
            AuditItem(source_entity="KCl 20mEq", mapped_output="KCl 20mEq PO daily"),
        ]

        ids = save_audit_trail(record_id, audit_items)
        assert len(ids) == 2
        assert all(isinstance(i, int) for i in ids)

    def test_items_retrievable_after_save(self, patched_db):
        record_id = db.insert_record("PT-001", "Sample note text.")
        audit_items = [
            AuditItem(source_entity="Lasix 40mg", mapped_output="Furosemide 40mg PO BID"),
            AuditItem(source_entity="KCl 20mEq", mapped_output="KCl 20mEq PO daily"),
            AuditItem(source_entity="Metoprolol 50mg", mapped_output="Metoprolol 50mg PO QD"),
        ]

        save_audit_trail(record_id, audit_items)
        stored = db.get_audit_items(record_id)

        assert len(stored) == 3
        entities = {item["source_entity"] for item in stored}
        assert "Lasix 40mg" in entities
        assert "KCl 20mEq" in entities
        assert "Metoprolol 50mg" in entities

    def test_items_start_unverified(self, patched_db):
        record_id = db.insert_record("PT-001", "Sample note text.")
        audit_items = [
            AuditItem(source_entity="Lasix 40mg", mapped_output="Furosemide 40mg PO BID"),
        ]

        save_audit_trail(record_id, audit_items)
        stored = db.get_audit_items(record_id)
        assert stored[0]["is_verified"] == 0

    def test_empty_list(self, patched_db):
        record_id = db.insert_record("PT-001", "Sample note text.")
        ids = save_audit_trail(record_id, [])
        assert ids == []

    def test_preserves_source_and_mapped_output(self, patched_db):
        record_id = db.insert_record("PT-001", "Sample note text.")
        audit_items = [
            AuditItem(
                source_entity="Amlodipine 5mg HOLD",
                mapped_output="Amlodipine 5mg — hold until follow-up with cardiology",
            ),
        ]

        save_audit_trail(record_id, audit_items)
        stored = db.get_audit_items(record_id)

        assert stored[0]["source_entity"] == "Amlodipine 5mg HOLD"
        assert stored[0]["mapped_output"] == "Amlodipine 5mg — hold until follow-up with cardiology"


class TestSaveAuditTrailIntegration:
    """Test audit trail with realistic extraction data."""

    def test_full_extraction_audit(self, patched_db, sample_extraction):
        record_id = db.insert_record("PT-001", "Full discharge note.")
        ids = save_audit_trail(record_id, sample_extraction.verification_audit)

        assert len(ids) == len(sample_extraction.verification_audit)

        stored = db.get_audit_items(record_id)
        assert len(stored) == len(sample_extraction.verification_audit)

        # Verify all items are unverified
        assert all(item["is_verified"] == 0 for item in stored)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

