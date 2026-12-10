"""Clarity Care – two-pass Gemini AI pipeline.

Pass 1: Extract structured entities from the raw discharge note.
Pass 2: Rewrite those entities in plain, empathetic, 6th-grade language.
"""

from __future__ import annotations

import asyncio
import json
import logging
from google import genai
from google.genai import types

from .config import get_settings
from .schemas import ExtractionResult, PlainLanguageResult

logger = logging.getLogger(__name__)

# Retry configuration
_MAX_RETRIES = 3
_RETRY_DELAY_SECONDS = 2.0


def _get_client() -> genai.Client:
    settings = get_settings()
    return genai.Client(api_key=settings.gemini_api_key)


# ── Pass 1 prompt ────────────────────────────────────────────

_PASS1_SYSTEM = """\
You are a clinical NLP extraction engine.  Your ONLY job is to parse a raw
clinician discharge note and return a structured JSON object.

ABSOLUTE RULES:
1. NEVER invent information not present in the note.
2. Use DUAL NOTATION: translate shorthand but keep the original in parentheses.
   Examples: "twice a day (BID)", "by mouth (PO)", "only when needed (PRN)",
   "once a day (qd)", "intravenous (IV)".
3. If logistics are missing (phone numbers, dates, clinic names), use the
   EXACT placeholder:  [Ask Your Nurse: Missing Detail]
4. Every medication in the note must appear in EXACTLY ONE of:
   start_or_changed, continue, or hold_or_stop.
5. Include ALL numbers with their units exactly as written in the note.
6. The verification_audit array must map every key clinical entity from the
   source note to where it appears in your output.
"""

_PASS1_USER = """\
Extract structured data from this discharge note:

---
{raw_note}
---

Return a JSON object with these fields:
- diagnosis_summary: string
- medications: {{ start_or_changed: [...], continue: [...], hold_or_stop: [...] }}
  Each medication has: name, dose, route, frequency, notes
- daily_care: string[]
- appointments_and_labs: string[]
- warning_signs: {{ call_doctor: string[], emergency_room: string[] }}
- verification_audit: {{ source_entity: string, mapped_output: string }}[]
"""


# ── Pass 2 prompt ────────────────────────────────────────────

_PASS2_SYSTEM = """\
You are a patient-education writer.  Rewrite the structured medical data
below into clear, warm, empathetic language at a 6th-grade reading level.

ABSOLUTE RULES:
1. NEVER invent information that is not in the input data.
2. Keep DUAL NOTATION: e.g. "twice a day (BID)", "by mouth (PO)".
3. Preserve every number and dosage EXACTLY as given.
4. Use the placeholder [Ask Your Nurse: Missing Detail] for anything missing.
5. Use short sentences.  Avoid medical jargon unless paired with a plain
   explanation.
6. Be encouraging and supportive in tone.
"""

_PASS2_USER = """\
Rewrite this structured medical data in plain language for the patient:

{extracted_json}

Return a JSON object with these fields:
- diagnosis_summary: string (plain language)
- medications: {{ start_or_changed: [...], continue: [...], hold_or_stop: [...] }}
  Each medication has: name, dose, route, frequency, notes  (all in plain language)
- daily_care: string[]  (plain language)
- appointments_and_labs: string[]  (plain language)
- warning_signs: {{ call_doctor: string[], emergency_room: string[] }}  (plain language)
"""


# ── Pipeline ─────────────────────────────────────────────────

def _extraction_schema():
    """Build the JSON schema dict for Gemini structured output (Pass 1)."""
    return {
        "type": "object",
        "properties": {
            "diagnosis_summary": {"type": "string"},
            "medications": {
                "type": "object",
                "properties": {
                    "start_or_changed": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "dose": {"type": "string"},
                                "route": {"type": "string"},
                                "frequency": {"type": "string"},
                                "notes": {"type": "string"},
                            },
                            "required": ["name", "dose", "route", "frequency", "notes"],
                        },
                    },
                    "continue": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "dose": {"type": "string"},
                                "route": {"type": "string"},
                                "frequency": {"type": "string"},
                                "notes": {"type": "string"},
                            },
                            "required": ["name", "dose", "route", "frequency", "notes"],
                        },
                    },
                    "hold_or_stop": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "dose": {"type": "string"},
                                "route": {"type": "string"},
                                "frequency": {"type": "string"},
                                "notes": {"type": "string"},
                            },
                            "required": ["name", "dose", "route", "frequency", "notes"],
                        },
                    },
                },
                "required": ["start_or_changed", "continue", "hold_or_stop"],
            },
            "daily_care": {"type": "array", "items": {"type": "string"}},
            "appointments_and_labs": {"type": "array", "items": {"type": "string"}},
            "warning_signs": {
                "type": "object",
                "properties": {
                    "call_doctor": {"type": "array", "items": {"type": "string"}},
                    "emergency_room": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["call_doctor", "emergency_room"],
            },
            "verification_audit": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "source_entity": {"type": "string"},
                        "mapped_output": {"type": "string"},
                    },
                    "required": ["source_entity", "mapped_output"],
                },
            },
        },
        "required": [
            "diagnosis_summary",
            "medications",
            "daily_care",
            "appointments_and_labs",
            "warning_signs",
            "verification_audit",
        ],
    }


def _plain_language_schema():
    """Build the JSON schema dict for Gemini structured output (Pass 2)."""
    return {
        "type": "object",
        "properties": {
            "diagnosis_summary": {"type": "string"},
            "medications": {
                "type": "object",
                "properties": {
                    "start_or_changed": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "dose": {"type": "string"},
                                "route": {"type": "string"},
                                "frequency": {"type": "string"},
                                "notes": {"type": "string"},
                            },
                            "required": ["name", "dose", "route", "frequency", "notes"],
                        },
                    },
                    "continue": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "dose": {"type": "string"},
                                "route": {"type": "string"},
                                "frequency": {"type": "string"},
                                "notes": {"type": "string"},
                            },
                            "required": ["name", "dose", "route", "frequency", "notes"],
                        },
                    },
                    "hold_or_stop": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "dose": {"type": "string"},
                                "route": {"type": "string"},
                                "frequency": {"type": "string"},
                                "notes": {"type": "string"},
                            },
                            "required": ["name", "dose", "route", "frequency", "notes"],
                        },
                    },
                },
                "required": ["start_or_changed", "continue", "hold_or_stop"],
            },
            "daily_care": {"type": "array", "items": {"type": "string"}},
            "appointments_and_labs": {"type": "array", "items": {"type": "string"}},
            "warning_signs": {
                "type": "object",
                "properties": {
                    "call_doctor": {"type": "array", "items": {"type": "string"}},
                    "emergency_room": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["call_doctor", "emergency_room"],
            },
        },
        "required": [
            "diagnosis_summary",
            "medications",
            "daily_care",
            "appointments_and_labs",
            "warning_signs",
        ],
    }


async def run_pass1(raw_note: str) -> ExtractionResult:
    """Pass 1: Extract structured entities from the raw note."""
    settings = get_settings()
    client = _get_client()

    last_error = None
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            response = client.models.generate_content(
                model=settings.gemini_model,
                contents=_PASS1_USER.format(raw_note=raw_note),
                config=types.GenerateContentConfig(
                    system_instruction=_PASS1_SYSTEM,
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_schema=_extraction_schema(),
                ),
            )

            data = json.loads(response.text)
            # Map "continue" key to "continue_meds" for Pydantic alias
            if "continue" in data.get("medications", {}):
                data["medications"]["continue_meds"] = data["medications"].pop("continue")
            return ExtractionResult(**data)

        except Exception as e:
            last_error = e
            logger.warning("Pass 1 attempt %d/%d failed: %s", attempt, _MAX_RETRIES, e)
            if attempt < _MAX_RETRIES:
                await asyncio.sleep(_RETRY_DELAY_SECONDS * attempt)

    raise RuntimeError(f"Pass 1 failed after {_MAX_RETRIES} attempts: {last_error}") from last_error


async def run_pass2(extraction: ExtractionResult) -> PlainLanguageResult:
    """Pass 2: Rewrite extracted data in plain, empathetic language."""
    settings = get_settings()
    client = _get_client()

    # Serialize extraction for the prompt, mapping continue_meds back to continue
    ext_dict = extraction.model_dump(by_alias=True)
    extracted_json = json.dumps(ext_dict, indent=2)

    last_error = None
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            response = client.models.generate_content(
                model=settings.gemini_model,
                contents=_PASS2_USER.format(extracted_json=extracted_json),
                config=types.GenerateContentConfig(
                    system_instruction=_PASS2_SYSTEM,
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_schema=_plain_language_schema(),
                ),
            )

            data = json.loads(response.text)
            if "continue" in data.get("medications", {}):
                data["medications"]["continue_meds"] = data["medications"].pop("continue")
            return PlainLanguageResult(**data)

        except Exception as e:
            last_error = e
            logger.warning("Pass 2 attempt %d/%d failed: %s", attempt, _MAX_RETRIES, e)
            if attempt < _MAX_RETRIES:
                await asyncio.sleep(_RETRY_DELAY_SECONDS * attempt)

    raise RuntimeError(f"Pass 2 failed after {_MAX_RETRIES} attempts: {last_error}") from last_error


async def run_pipeline(raw_note: str) -> tuple[ExtractionResult, PlainLanguageResult]:
    """Run the full two-pass pipeline."""
    extraction = await run_pass1(raw_note)
    plain = await run_pass2(extraction)
    return extraction, plain
