"""Clarity Care – PDF export using ReportLab."""

from __future__ import annotations

import io
import json
import logging
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    HRFlowable,
)
from reportlab.lib.enums import TA_LEFT, TA_CENTER

logger = logging.getLogger(__name__)


def _build_styles():
    """Build custom paragraph styles for the PDF."""
    styles = getSampleStyleSheet()

    styles.add(ParagraphStyle(
        "ClarityTitle",
        parent=styles["Title"],
        fontSize=22,
        textColor=HexColor("#1a73e8"),
        spaceAfter=6,
        alignment=TA_CENTER,
    ))
    styles.add(ParagraphStyle(
        "ClaritySubtitle",
        parent=styles["Normal"],
        fontSize=10,
        textColor=HexColor("#5f6368"),
        spaceAfter=16,
        alignment=TA_CENTER,
    ))
    styles.add(ParagraphStyle(
        "SectionHeading",
        parent=styles["Heading2"],
        fontSize=14,
        textColor=HexColor("#1a73e8"),
        spaceBefore=14,
        spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        "BodyText6",
        parent=styles["BodyText"],
        fontSize=11,
        leading=15,
        spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        "WarningText",
        parent=styles["BodyText"],
        fontSize=11,
        leading=15,
        textColor=HexColor("#d93025"),
        spaceAfter=4,
    ))

    return styles


def _med_table(meds: list[dict], styles) -> Table | None:
    """Build a medication table."""
    if not meds:
        return None

    header = ["Medication", "Dose", "Route", "Frequency", "Notes"]
    data = [header]
    for m in meds:
        data.append([
            m.get("name", ""),
            m.get("dose", ""),
            m.get("route", ""),
            m.get("frequency", ""),
            m.get("notes", ""),
        ])

    t = Table(data, colWidths=[1.4 * inch, 0.8 * inch, 0.9 * inch, 1.2 * inch, 2.0 * inch])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HexColor("#e8f0fe")),
        ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#1a73e8")),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (0, 0), (-1, -1), "LEFT"),
        ("GRID", (0, 0), (-1, -1), 0.5, HexColor("#dadce0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def generate_pdf(record: dict, instructions: dict) -> bytes:
    """Generate a patient instruction PDF and return raw bytes."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
    )

    styles = _build_styles()
    story: list = []

    # ── Title ────────────────────────────────────────────
    story.append(Paragraph("Clarity Care", styles["ClarityTitle"]))
    story.append(Paragraph("Your Discharge Instructions", styles["ClaritySubtitle"]))
    story.append(Paragraph(
        f"Patient Reference: {record.get('patient_ref', 'N/A')}",
        styles["ClaritySubtitle"],
    ))
    story.append(HRFlowable(width="100%", color=HexColor("#1a73e8"), thickness=1))
    story.append(Spacer(1, 12))

    # Parse JSON fields
    plain_language = instructions.get("plain_language", "")
    meds_data = json.loads(instructions.get("medications_json", "{}"))
    care_data = json.loads(instructions.get("care_json", "[]"))
    alerts_data = json.loads(instructions.get("alerts_json", "{}"))

    # ── Diagnosis ────────────────────────────────────────
    if plain_language:
        try:
            pl = json.loads(plain_language)
            diag = pl.get("diagnosis_summary", "")
        except (json.JSONDecodeError, AttributeError):
            diag = ""
    else:
        diag = ""

    if diag:
        story.append(Paragraph("What Happened", styles["SectionHeading"]))
        story.append(Paragraph(diag, styles["BodyText6"]))
        story.append(Spacer(1, 8))

    # ── Medications ──────────────────────────────────────
    for label, key in [
        ("New or Changed Medications", "start_or_changed"),
        ("Medications to Continue", "continue"),
        ("Medications to Hold or Stop", "hold_or_stop"),
    ]:
        items = meds_data.get(key, [])
        if items:
            story.append(Paragraph(label, styles["SectionHeading"]))
            tbl = _med_table(items, styles)
            if tbl:
                story.append(tbl)
            story.append(Spacer(1, 8))

    # ── Daily Care ───────────────────────────────────────
    if care_data:
        story.append(Paragraph("Daily Care", styles["SectionHeading"]))
        if isinstance(care_data, list):
            for item in care_data:
                story.append(Paragraph(f"• {item}", styles["BodyText6"]))
        story.append(Spacer(1, 8))

    # ── Appointments & Labs ──────────────────────────────
    appts = alerts_data.get("appointments_and_labs", [])
    if appts:
        story.append(Paragraph("Appointments & Labs", styles["SectionHeading"]))
        for item in appts:
            story.append(Paragraph(f"• {item}", styles["BodyText6"]))
        story.append(Spacer(1, 8))

    # ── Warning Signs ────────────────────────────────────
    warnings = alerts_data.get("warning_signs", {})
    call_doc = warnings.get("call_doctor", [])
    er = warnings.get("emergency_room", [])

    if call_doc:
        story.append(Paragraph("⚠ Call Your Doctor If…", styles["SectionHeading"]))
        for item in call_doc:
            story.append(Paragraph(f"• {item}", styles["WarningText"]))
        story.append(Spacer(1, 8))

    if er:
        story.append(Paragraph("🚨 Go to the Emergency Room If…", styles["SectionHeading"]))
        for item in er:
            story.append(Paragraph(f"• {item}", styles["WarningText"]))
        story.append(Spacer(1, 8))

    # ── Footer ───────────────────────────────────────────
    story.append(Spacer(1, 20))
    story.append(HRFlowable(width="100%", color=HexColor("#dadce0"), thickness=0.5))
    story.append(Paragraph(
        "This document was generated by Clarity Care and verified by nursing staff.",
        styles["ClaritySubtitle"],
    ))

    doc.build(story)
    pdf_bytes = buf.getvalue()
    logger.debug("Generated PDF for patient_ref=%s (%d bytes)", record.get("patient_ref", "N/A"), len(pdf_bytes))
    return pdf_bytes
