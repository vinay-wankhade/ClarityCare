"""Clarity Care – Pydantic schemas for the AI pipeline and API."""

from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


# ── Medication item ──────────────────────────────────────────

class MedicationItem(BaseModel):
    name: str = Field(..., description="Medication name")
    dose: str = Field(..., description="Dosage, e.g. '40 mg'")
    route: str = Field(..., description="Route, e.g. 'by mouth (PO)'")
    frequency: str = Field(..., description="Frequency, e.g. 'twice a day (BID)'")
    notes: str = Field("", description="Extra instructions")


class MedicationsBlock(BaseModel):
    start_or_changed: list[MedicationItem] = Field(default_factory=list)
    continue_meds: list[MedicationItem] = Field(default_factory=list, alias="continue")
    hold_or_stop: list[MedicationItem] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


# ── Warning signs ────────────────────────────────────────────

class WarningSigns(BaseModel):
    call_doctor: list[str] = Field(default_factory=list)
    emergency_room: list[str] = Field(default_factory=list)


# ── Audit trail item ────────────────────────────────────────

class AuditItem(BaseModel):
    source_entity: str
    mapped_output: str


# ── Pass 1: Extraction schema (strict JSON from Gemini) ─────

class ExtractionResult(BaseModel):
    diagnosis_summary: str = ""
    medications: MedicationsBlock = Field(default_factory=MedicationsBlock)
    daily_care: list[str] = Field(default_factory=list)
    appointments_and_labs: list[str] = Field(default_factory=list)
    warning_signs: WarningSigns = Field(default_factory=WarningSigns)
    verification_audit: list[AuditItem] = Field(default_factory=list)


# ── Pass 2: Plain-language rewrite ──────────────────────────

class PlainLanguageResult(BaseModel):
    diagnosis_summary: str = ""
    medications: MedicationsBlock = Field(default_factory=MedicationsBlock)
    daily_care: list[str] = Field(default_factory=list)
    appointments_and_labs: list[str] = Field(default_factory=list)
    warning_signs: WarningSigns = Field(default_factory=WarningSigns)


# ── API request / response ──────────────────────────────────

class RecordCreateRequest(BaseModel):
    patient_ref: str = Field(..., min_length=1, description="Patient reference ID")
    raw_note: str = Field(..., min_length=10, description="Raw clinician discharge note")


class GuardrailWarning(BaseModel):
    missing_values: list[str] = Field(default_factory=list)
    message: str = ""


class RecordResponse(BaseModel):
    id: int
    patient_ref: str
    raw_note: str
    status: str
    extraction: Optional[ExtractionResult] = None
    plain_language: Optional[PlainLanguageResult] = None
    audit: list[AuditItem] = Field(default_factory=list)
    guardrail_warnings: Optional[GuardrailWarning] = None


class AuditCheckResponse(BaseModel):
    id: int
    record_id: int
    source_entity: str
    mapped_output: str
    is_verified: bool


class VerifyRequest(BaseModel):
    """Optional body for verify endpoint."""
    pass
