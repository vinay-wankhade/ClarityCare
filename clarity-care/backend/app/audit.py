"""Clarity Care – audit trail helpers."""

from __future__ import annotations

import logging

from .schemas import AuditItem
from . import db

logger = logging.getLogger(__name__)


def save_audit_trail(record_id: int, audit_items: list[AuditItem]) -> list[int]:
    """Persist verification_audit items from Pass 1 to the audit_checklist table."""
    ids: list[int] = []
    for item in audit_items:
        aid = db.insert_audit_item(
            record_id=record_id,
            source_entity=item.source_entity,
            mapped_output=item.mapped_output,
        )
        ids.append(aid)
    logger.debug("Saved %d audit item(s) for record id=%d", len(ids), record_id)
    return ids
