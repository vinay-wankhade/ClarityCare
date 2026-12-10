"""Clarity Care – FastAPI application entry point."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse

from .config import get_settings
from .schemas import (
    RecordCreateRequest,
    RecordResponse,
    AuditCheckResponse,
    GuardrailWarning,
    ExtractionResult,
    PlainLanguageResult,
    AuditItem,
)
from . import db
from .llm import run_pipeline
from .guardrails import check_output_coverage
from .audit import save_audit_trail
from .pdf import generate_pdf

# ── App setup ────────────────────────────────────────────────

_settings = get_settings()

logging.basicConfig(
    level=logging.DEBUG if _settings.app_env == "development" else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Clarity Care",
    description="Healthcare discharge note → patient instruction sheet converter",
    version="1.0.0",
)

# ── CORS ─────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve frontend static files
_frontend_dir = Path(__file__).resolve().parents[2] / "frontend"
if _frontend_dir.exists():
    app.mount("/static", StaticFiles(directory=str(_frontend_dir)), name="static")


@app.get("/", response_class=HTMLResponse)
async def serve_index():
    index_path = _frontend_dir / "index.html"
    if not index_path.exists():
        raise HTTPException(404, "Frontend not found")
    return index_path.read_text(encoding="utf-8")


# ── API endpoints ────────────────────────────────────────────


@app.post("/api/records", response_model=RecordResponse)
async def create_record(req: RecordCreateRequest):
    """Submit a raw discharge note → run AI pipeline → save → return result."""
    settings = get_settings()

    if not settings.gemini_api_key:
        raise HTTPException(500, "GEMINI_API_KEY not configured")

    # 1. Save raw record
    record_id = db.insert_record(req.patient_ref, req.raw_note)
    logger.info("Created discharge record id=%d patient_ref=%s", record_id, req.patient_ref)

    # 2. Run two-pass AI pipeline
    try:
        extraction, plain = await run_pipeline(req.raw_note)
    except Exception as e:
        logger.exception("AI pipeline failed for record id=%d", record_id)
        db.update_record_status(record_id, "pending")
        raise HTTPException(500, f"AI pipeline error: {str(e)}")

    # 3. Serialize and save structured instructions
    ext_dict = extraction.model_dump(by_alias=True)
    plain_dict = plain.model_dump(by_alias=True)

    medications_json = json.dumps(ext_dict.get("medications", {}))
    care_json = json.dumps(ext_dict.get("daily_care", []))
    alerts_json = json.dumps({
        "appointments_and_labs": ext_dict.get("appointments_and_labs", []),
        "warning_signs": ext_dict.get("warning_signs", {}),
    })
    plain_language = json.dumps(plain_dict)

    db.insert_structured_instructions(
        record_id=record_id,
        medications_json=medications_json,
        care_json=care_json,
        alerts_json=alerts_json,
        plain_language=plain_language,
    )

    # 4. Save audit trail
    save_audit_trail(record_id, extraction.verification_audit)

    # 5. Run guardrails
    generated_text = json.dumps(ext_dict) + " " + json.dumps(plain_dict)
    missing = check_output_coverage(req.raw_note, generated_text)

    guardrail_warnings = None
    if missing:
        guardrail_warnings = GuardrailWarning(
            missing_values=missing,
            message=f"⚠ {len(missing)} value(s) from the source note may be missing from the output. Nurse review required.",
        )

    # 6. Update status
    db.update_record_status(record_id, "needs_review")

    # 7. Build response
    audit_items = db.get_audit_items(record_id)
    return RecordResponse(
        id=record_id,
        patient_ref=req.patient_ref,
        raw_note=req.raw_note,
        status="needs_review",
        extraction=extraction,
        plain_language=plain,
        audit=[AuditItem(source_entity=a["source_entity"], mapped_output=a["mapped_output"]) for a in audit_items],
        guardrail_warnings=guardrail_warnings,
    )


@app.get("/api/records/{record_id}", response_model=RecordResponse)
async def get_record(record_id: int):
    """Fetch a record with its structured instructions and audit trail."""
    record = db.get_record(record_id)
    if not record:
        raise HTTPException(404, "Record not found")

    instructions = db.get_structured_instructions(record_id)
    audit_items = db.get_audit_items(record_id)

    extraction = None
    plain_language = None

    if instructions:
        # Reconstruct extraction from stored JSON
        meds = json.loads(instructions["medications_json"])
        care = json.loads(instructions["care_json"])
        alerts = json.loads(instructions["alerts_json"])

        ext_dict = {
            "diagnosis_summary": "",
            "medications": meds,
            "daily_care": care,
            "appointments_and_labs": alerts.get("appointments_and_labs", []),
            "warning_signs": alerts.get("warning_signs", {}),
            "verification_audit": [
                {"source_entity": a["source_entity"], "mapped_output": a["mapped_output"]}
                for a in audit_items
            ],
        }
        # Fix alias
        if "continue" in ext_dict["medications"]:
            ext_dict["medications"]["continue_meds"] = ext_dict["medications"].pop("continue")

        extraction = ExtractionResult(**ext_dict)

        # Parse plain language
        if instructions.get("plain_language"):
            try:
                pl_dict = json.loads(instructions["plain_language"])
                if "continue" in pl_dict.get("medications", {}):
                    pl_dict["medications"]["continue_meds"] = pl_dict["medications"].pop("continue")
                plain_language = PlainLanguageResult(**pl_dict)
            except (json.JSONDecodeError, Exception):
                pass

    # Run guardrails check
    guardrail_warnings = None
    if instructions:
        generated_text = (
            instructions["medications_json"]
            + " " + instructions["care_json"]
            + " " + instructions["alerts_json"]
            + " " + instructions.get("plain_language", "")
        )
        missing = check_output_coverage(record["raw_note"], generated_text)
        if missing:
            guardrail_warnings = GuardrailWarning(
                missing_values=missing,
                message=f"⚠ {len(missing)} value(s) from the source note may be missing.",
            )

    return RecordResponse(
        id=record["id"],
        patient_ref=record["patient_ref"],
        raw_note=record["raw_note"],
        status=record["status"],
        extraction=extraction,
        plain_language=plain_language,
        audit=[AuditItem(source_entity=a["source_entity"], mapped_output=a["mapped_output"]) for a in audit_items],
        guardrail_warnings=guardrail_warnings,
    )


@app.get("/api/records/{record_id}/audit")
async def get_audit_items(record_id: int):
    """Get all audit checklist items for a record."""
    record = db.get_record(record_id)
    if not record:
        raise HTTPException(404, "Record not found")

    items = db.get_audit_items(record_id)
    return [
        AuditCheckResponse(
            id=item["id"],
            record_id=item["record_id"],
            source_entity=item["source_entity"],
            mapped_output=item["mapped_output"],
            is_verified=bool(item["is_verified"]),
        )
        for item in items
    ]


@app.patch("/api/audit/{item_id}", response_model=AuditCheckResponse)
async def verify_audit_item(item_id: int):
    """Nurse marks an audit checklist item as verified."""
    item = db.get_audit_item(item_id)
    if not item:
        raise HTTPException(404, "Audit item not found")

    new_state = not bool(item["is_verified"])
    db.update_audit_item_verified(item_id, new_state)

    return AuditCheckResponse(
        id=item["id"],
        record_id=item["record_id"],
        source_entity=item["source_entity"],
        mapped_output=item["mapped_output"],
        is_verified=new_state,
    )


@app.post("/api/records/{record_id}/verify")
async def verify_record(record_id: int):
    """Mark a record as verified.

    Only succeeds if ALL hold_or_stop medication audit items are checked.
    """
    record = db.get_record(record_id)
    if not record:
        raise HTTPException(404, "Record not found")

    if record["status"] not in ("needs_review",):
        raise HTTPException(400, f"Cannot verify a record with status '{record['status']}'")

    # Check that all hold/stop items are verified
    if not db.are_all_hold_stop_verified(record_id):
        raise HTTPException(
            400,
            "Cannot verify: not all hold/stop medication audit items have been checked by a nurse.",
        )

    db.update_record_status(record_id, "verified")
    logger.info("Record id=%d verified by nurse", record_id)
    return {"status": "verified", "record_id": record_id}


@app.get("/api/records/{record_id}/export")
async def export_pdf(record_id: int):
    """Generate and return a PDF of the patient instructions."""
    record = db.get_record(record_id)
    if not record:
        raise HTTPException(404, "Record not found")

    if record["status"] not in ("verified", "exported"):
        raise HTTPException(400, f"Record must be verified before export. Current status: '{record['status']}'")

    instructions = db.get_structured_instructions(record_id)
    if not instructions:
        raise HTTPException(404, "No structured instructions found")

    pdf_bytes = generate_pdf(record, instructions)
    db.update_record_status(record_id, "exported")
    logger.info("Exported PDF for record id=%d (%d bytes)", record_id, len(pdf_bytes))

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=clarity_care_{record_id}.pdf",
        },
    )
