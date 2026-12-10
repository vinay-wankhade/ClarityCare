-- Clarity Care Database Schema
-- Works with both PostgreSQL (Supabase) and SQLite

CREATE TABLE IF NOT EXISTS discharge_records (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_ref     TEXT NOT NULL,
    raw_note        TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending','needs_review','verified','exported')),
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS structured_instructions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id       INTEGER NOT NULL UNIQUE,
    medications_json TEXT NOT NULL,   -- JSON string
    care_json       TEXT NOT NULL,    -- JSON string
    alerts_json     TEXT NOT NULL,    -- JSON string
    plain_language  TEXT NOT NULL DEFAULT '',  -- Pass 2 rewritten text
    FOREIGN KEY (record_id) REFERENCES discharge_records(id)
);

CREATE TABLE IF NOT EXISTS audit_checklist (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id       INTEGER NOT NULL,
    source_entity   TEXT NOT NULL,
    mapped_output   TEXT NOT NULL,
    is_verified     INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (record_id) REFERENCES discharge_records(id)
);
