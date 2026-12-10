"""Clarity Care – database layer with Supabase PG / SQLite fallback."""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from contextlib import contextmanager
from typing import Any

from .config import get_settings

logger = logging.getLogger(__name__)

_conn: sqlite3.Connection | None = None


def _get_conn() -> sqlite3.Connection:
    """Return (and lazily create) the module-level SQLite connection."""
    global _conn
    if _conn is None:
        settings = get_settings()
        db_path = Path(settings.sqlite_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(str(db_path), check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _init_tables(_conn)
        logger.info("Initialized SQLite database at %s", db_path)
    return _conn


def _init_tables(conn: sqlite3.Connection) -> None:
    """Create tables if they don't exist."""
    schema_path = Path(__file__).resolve().parents[2] / "db" / "schema.sql"
    if schema_path.exists():
        conn.executescript(schema_path.read_text(encoding="utf-8"))
    conn.commit()


# ── Public helpers ───────────────────────────────────────────

@contextmanager
def get_db():
    """Yield a sqlite3 connection and commit on success."""
    conn = _get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def insert_record(patient_ref: str, raw_note: str) -> int:
    """Insert a new discharge record, return its id."""
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO discharge_records (patient_ref, raw_note, status) VALUES (?, ?, 'pending')",
            (patient_ref, raw_note),
        )
        return cur.lastrowid  # type: ignore[return-value]


def update_record_status(record_id: int, status: str) -> None:
    with get_db() as conn:
        conn.execute(
            "UPDATE discharge_records SET status = ? WHERE id = ?",
            (status, record_id),
        )


def get_record(record_id: int) -> dict[str, Any] | None:
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM discharge_records WHERE id = ?", (record_id,)
        ).fetchone()
        return dict(row) if row else None


def insert_structured_instructions(
    record_id: int,
    medications_json: str,
    care_json: str,
    alerts_json: str,
    plain_language: str = "",
) -> int:
    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO structured_instructions
               (record_id, medications_json, care_json, alerts_json, plain_language)
               VALUES (?, ?, ?, ?, ?)""",
            (record_id, medications_json, care_json, alerts_json, plain_language),
        )
        return cur.lastrowid  # type: ignore[return-value]


def get_structured_instructions(record_id: int) -> dict[str, Any] | None:
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM structured_instructions WHERE record_id = ?", (record_id,)
        ).fetchone()
        return dict(row) if row else None


def insert_audit_item(record_id: int, source_entity: str, mapped_output: str) -> int:
    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO audit_checklist
               (record_id, source_entity, mapped_output, is_verified)
               VALUES (?, ?, ?, 0)""",
            (record_id, source_entity, mapped_output),
        )
        return cur.lastrowid  # type: ignore[return-value]


def get_audit_items(record_id: int) -> list[dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_checklist WHERE record_id = ?", (record_id,)
        ).fetchall()
        return [dict(r) for r in rows]


def get_audit_item(item_id: int) -> dict[str, Any] | None:
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM audit_checklist WHERE id = ?", (item_id,)
        ).fetchone()
        return dict(row) if row else None


def update_audit_item_verified(item_id: int, is_verified: bool) -> None:
    with get_db() as conn:
        conn.execute(
            "UPDATE audit_checklist SET is_verified = ? WHERE id = ?",
            (1 if is_verified else 0, item_id),
        )


def are_all_hold_stop_verified(record_id: int) -> bool:
    """Check if every hold_or_stop medication's audit item is verified."""
    instructions = get_structured_instructions(record_id)
    if not instructions:
        return False

    meds = json.loads(instructions["medications_json"])
    hold_stop_names = {
        m["name"].lower().strip()
        for m in meds.get("hold_or_stop", [])
    }

    if not hold_stop_names:
        return True  # Nothing to verify

    audit_items = get_audit_items(record_id)
    for item in audit_items:
        source_lower = item["source_entity"].lower().strip()
        # Check if this audit item corresponds to a hold/stop med
        if any(name in source_lower for name in hold_stop_names):
            if not item["is_verified"]:
                return False

    return True


def are_all_audit_items_verified(record_id: int) -> bool:
    """Check if ALL audit items for this record are verified."""
    audit_items = get_audit_items(record_id)
    if not audit_items:
        return False
    return all(item["is_verified"] for item in audit_items)
