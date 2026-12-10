"""Tests for the database layer (db.py)."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from backend.app import db


class TestInsertRecord:
    def test_returns_integer_id(self, patched_db):
        record_id = db.insert_record("PT-001", "Sample discharge note text here.")
        assert isinstance(record_id, int)
        assert record_id >= 1

    def test_default_status_is_pending(self, patched_db):
        record_id = db.insert_record("PT-001", "Some note text.")
        record = db.get_record(record_id)
        assert record["status"] == "pending"

    def test_stores_patient_ref_and_note(self, patched_db):
        record_id = db.insert_record("PT-999", "My discharge note.")
        record = db.get_record(record_id)
        assert record["patient_ref"] == "PT-999"
        assert record["raw_note"] == "My discharge note."

    def test_multiple_records_get_unique_ids(self, patched_db):
        id1 = db.insert_record("PT-001", "Note 1")
        id2 = db.insert_record("PT-002", "Note 2")
        assert id1 != id2


class TestGetRecord:
    def test_returns_none_for_missing(self, patched_db):
        result = db.get_record(9999)
        assert result is None

    def test_returns_dict(self, patched_db):
        record_id = db.insert_record("PT-001", "A note.")
        result = db.get_record(record_id)
        assert isinstance(result, dict)
        assert "id" in result
        assert "patient_ref" in result
        assert "raw_note" in result
        assert "status" in result


class TestUpdateRecordStatus:
    def test_updates_status(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        db.update_record_status(record_id, "needs_review")
        record = db.get_record(record_id)
        assert record["status"] == "needs_review"

    def test_status_transitions(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")

        for status in ["needs_review", "verified", "exported"]:
            db.update_record_status(record_id, status)
            record = db.get_record(record_id)
            assert record["status"] == status


class TestStructuredInstructions:
    def test_insert_and_get(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        meds = json.dumps({"start_or_changed": [], "continue": [], "hold_or_stop": []})
        care = json.dumps(["Weigh daily"])
        alerts = json.dumps({"appointments_and_labs": [], "warning_signs": {}})
        plain = json.dumps({"diagnosis_summary": "Heart failure"})

        inst_id = db.insert_structured_instructions(record_id, meds, care, alerts, plain)
        assert isinstance(inst_id, int)

        result = db.get_structured_instructions(record_id)
        assert result is not None
        assert result["record_id"] == record_id
        assert json.loads(result["medications_json"]) == json.loads(meds)
        assert json.loads(result["care_json"]) == json.loads(care)
        assert json.loads(result["alerts_json"]) == json.loads(alerts)
        assert result["plain_language"] == plain

    def test_returns_none_for_missing(self, patched_db):
        result = db.get_structured_instructions(9999)
        assert result is None


class TestAuditItems:
    def test_insert_and_get(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        aid = db.insert_audit_item(record_id, "Lasix 40mg", "Furosemide 40mg PO BID")
        assert isinstance(aid, int)

        items = db.get_audit_items(record_id)
        assert len(items) == 1
        assert items[0]["source_entity"] == "Lasix 40mg"
        assert items[0]["mapped_output"] == "Furosemide 40mg PO BID"
        assert items[0]["is_verified"] == 0

    def test_get_single_audit_item(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        aid = db.insert_audit_item(record_id, "KCl 20mEq", "KCl 20mEq PO daily")

        item = db.get_audit_item(aid)
        assert item is not None
        assert item["id"] == aid
        assert item["source_entity"] == "KCl 20mEq"

    def test_get_missing_audit_item(self, patched_db):
        result = db.get_audit_item(9999)
        assert result is None

    def test_multiple_items_per_record(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        db.insert_audit_item(record_id, "Item 1", "Output 1")
        db.insert_audit_item(record_id, "Item 2", "Output 2")
        db.insert_audit_item(record_id, "Item 3", "Output 3")

        items = db.get_audit_items(record_id)
        assert len(items) == 3

    def test_empty_items_for_new_record(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        items = db.get_audit_items(record_id)
        assert items == []


class TestUpdateAuditItemVerified:
    def test_verify_item(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        aid = db.insert_audit_item(record_id, "Lasix 40mg", "Furosemide 40mg PO BID")

        db.update_audit_item_verified(aid, True)
        item = db.get_audit_item(aid)
        assert item["is_verified"] == 1

    def test_unverify_item(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        aid = db.insert_audit_item(record_id, "Lasix 40mg", "Furosemide 40mg PO BID")

        db.update_audit_item_verified(aid, True)
        db.update_audit_item_verified(aid, False)
        item = db.get_audit_item(aid)
        assert item["is_verified"] == 0


class TestAreAllHoldStopVerified:
    def test_no_instructions_returns_false(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        assert db.are_all_hold_stop_verified(record_id) is False

    def test_no_hold_stop_meds_returns_true(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        meds = json.dumps({"start_or_changed": [], "continue": [], "hold_or_stop": []})
        db.insert_structured_instructions(record_id, meds, "[]", "{}", "")
        assert db.are_all_hold_stop_verified(record_id) is True

    def test_unverified_hold_stop_returns_false(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        meds = json.dumps({
            "start_or_changed": [],
            "continue": [],
            "hold_or_stop": [{"name": "Amlodipine", "dose": "5mg", "route": "PO", "frequency": "QD", "notes": ""}],
        })
        db.insert_structured_instructions(record_id, meds, "[]", "{}", "")
        db.insert_audit_item(record_id, "Amlodipine 5mg HOLD", "Amlodipine 5mg — hold")

        assert db.are_all_hold_stop_verified(record_id) is False

    def test_verified_hold_stop_returns_true(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        meds = json.dumps({
            "start_or_changed": [],
            "continue": [],
            "hold_or_stop": [{"name": "Amlodipine", "dose": "5mg", "route": "PO", "frequency": "QD", "notes": ""}],
        })
        db.insert_structured_instructions(record_id, meds, "[]", "{}", "")
        aid = db.insert_audit_item(record_id, "Amlodipine 5mg HOLD", "Amlodipine 5mg — hold")
        db.update_audit_item_verified(aid, True)

        assert db.are_all_hold_stop_verified(record_id) is True


class TestAreAllAuditItemsVerified:
    def test_no_items_returns_false(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        assert db.are_all_audit_items_verified(record_id) is False

    def test_all_verified(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        a1 = db.insert_audit_item(record_id, "Item 1", "Out 1")
        a2 = db.insert_audit_item(record_id, "Item 2", "Out 2")
        db.update_audit_item_verified(a1, True)
        db.update_audit_item_verified(a2, True)
        assert db.are_all_audit_items_verified(record_id) is True

    def test_partial_verified(self, patched_db):
        record_id = db.insert_record("PT-001", "Note.")
        a1 = db.insert_audit_item(record_id, "Item 1", "Out 1")
        a2 = db.insert_audit_item(record_id, "Item 2", "Out 2")
        db.update_audit_item_verified(a1, True)
        assert db.are_all_audit_items_verified(record_id) is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

