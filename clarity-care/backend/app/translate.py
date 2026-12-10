"""Clarity Care – translation / language helpers.

Currently a placeholder for future multi-language support.
The dual-notation logic (e.g. "twice a day (BID)") is handled
directly in the Gemini prompts (llm.py).
"""

from __future__ import annotations


# Common medical abbreviation expansions used for reference
ABBREVIATIONS = {
    "BID": "twice a day",
    "TID": "three times a day",
    "QID": "four times a day",
    "QD": "once a day",
    "QHS": "at bedtime",
    "PRN": "only when needed",
    "PO": "by mouth",
    "IV": "intravenous",
    "IM": "intramuscular",
    "SQ": "subcutaneous",
    "SubQ": "subcutaneous",
    "SL": "under the tongue",
    "PR": "rectal",
    "AC": "before meals",
    "PC": "after meals",
    "NPO": "nothing by mouth",
    "SOB": "shortness of breath",
    "CP": "chest pain",
    "HTN": "high blood pressure",
    "DM": "diabetes",
    "CHF": "congestive heart failure",
    "COPD": "chronic obstructive pulmonary disease",
    "MI": "heart attack",
    "CVA": "stroke",
    "DVT": "deep vein thrombosis",
    "PE": "pulmonary embolism",
    "URI": "upper respiratory infection",
    "UTI": "urinary tract infection",
    "CKD": "chronic kidney disease",
    "ESRD": "end-stage renal disease",
    "ABX": "antibiotics",
    "Rx": "prescription",
    "Dx": "diagnosis",
    "Tx": "treatment",
    "Hx": "history",
    "Sx": "symptoms",
    "Fx": "fracture",
}


def expand_abbreviation(abbrev: str) -> str | None:
    """Return the plain-language expansion of a medical abbreviation, or None."""
    return ABBREVIATIONS.get(abbrev.upper())
