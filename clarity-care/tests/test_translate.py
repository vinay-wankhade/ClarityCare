"""Unit tests for translate.py – medical abbreviation expansion helper."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.translate import ABBREVIATIONS, expand_abbreviation


class TestExpandAbbreviation:
    def test_known_abbreviations(self):
        assert expand_abbreviation("BID") == "twice a day"
        assert expand_abbreviation("PO") == "by mouth"
        assert expand_abbreviation("SOB") == "shortness of breath"

    def test_case_insensitive(self):
        assert expand_abbreviation("bid") == "twice a day"
        assert expand_abbreviation("Prn") == "only when needed"

    def test_unknown_returns_none(self):
        assert expand_abbreviation("UNKNOWN_CODE") is None

    def test_abbreviations_dict_populated(self):
        assert len(ABBREVIATIONS) >= 30

