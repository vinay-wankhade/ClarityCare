"""Unit tests for guardrails.py – numeric token extraction and coverage checking."""

import sys
from pathlib import Path

# Ensure backend package is importable
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from backend.app.guardrails import extract_numeric_tokens, check_output_coverage


# ── extract_numeric_tokens ────────────────────────────────


class TestExtractNumericTokens:
    """Tests for the regex-based number+unit extraction."""

    def test_basic_mg(self):
        tokens = extract_numeric_tokens("Start Lasix 40mg PO BID")
        assert "40mg" in tokens

    def test_meq(self):
        tokens = extract_numeric_tokens("KCl 20mEq daily")
        assert "20mEq" in tokens

    def test_decimal_liters(self):
        tokens = extract_numeric_tokens("Fluid restriction: 1.5L/day")
        assert any("1.5" in t for t in tokens)

    def test_grams(self):
        tokens = extract_numeric_tokens("Low sodium diet: <2g Na/day")
        assert any("2g" in t or "2" in t for t in tokens)

    def test_range(self):
        """Ranges like 5-7 should be captured."""
        tokens = extract_numeric_tokens("Follow up in 5-7 days")
        joined = " ".join(tokens)
        assert "5" in joined and "7" in joined

    def test_plain_number(self):
        tokens = extract_numeric_tokens("age 64, male patient")
        assert any("64" in t for t in tokens)

    def test_percentage(self):
        tokens = extract_numeric_tokens("EF 35%")
        assert any("35" in t for t in tokens)

    def test_bpm(self):
        tokens = extract_numeric_tokens("HR >120 bpm")
        assert any("120" in t for t in tokens)

    def test_multiple_tokens(self):
        text = "Lasix 40mg BID, KCl 20mEq daily, Metoprolol 25mg QD"
        tokens = extract_numeric_tokens(text)
        values = " ".join(tokens)
        assert "40" in values
        assert "20" in values
        assert "25" in values

    def test_empty_string(self):
        tokens = extract_numeric_tokens("")
        assert tokens == []

    def test_no_numbers(self):
        tokens = extract_numeric_tokens("Take medication by mouth daily")
        assert tokens == []

    def test_deduplication(self):
        """Same value appearing twice should only appear once."""
        tokens = extract_numeric_tokens("Take 40mg in AM and 40mg in PM")
        count_40 = sum(1 for t in tokens if "40" in t)
        assert count_40 == 1

    def test_weight_lbs(self):
        tokens = extract_numeric_tokens("weight gain >3lbs")
        assert any("3" in t for t in tokens)

    def test_complex_note(self):
        """Test with a realistic discharge note snippet."""
        note = """
        Dx: CHF exacerbation. EF 35%. BNP 1840.
        Start Furosemide 40mg PO BID.
        KCl 20mEq PO daily.
        Metoprolol 50mg PO QD (was 25mg).
        Continue Lisinopril 10mg PO QD.
        Continue Atorvastatin 40mg PO QHS.
        Continue Metformin 1000mg PO BID.
        Hold Amlodipine 5mg.
        Fluid restriction: 1.5L/day.
        Diet: <2g Na/day.
        F/u in 5-7 days.
        ER if HR >120 bpm or <50 bpm.
        Weight gain >3lbs/day or >5lbs/week.
        """
        tokens = extract_numeric_tokens(note)
        values = " ".join(tokens)

        # Key values must be captured
        assert "35" in values   # EF
        assert "1840" in values # BNP
        assert "40" in values   # Furosemide dose
        assert "20" in values   # KCl dose
        assert "50" in values   # Metoprolol
        assert "10" in values   # Lisinopril
        assert "1000" in values # Metformin
        assert "5" in values    # Amlodipine


# ── check_output_coverage ─────────────────────────────────


class TestCheckOutputCoverage:
    """Tests for the guardrail coverage checker."""

    def test_all_present(self):
        raw = "Lasix 40mg PO BID, KCl 20mEq daily"
        output = "Take Lasix 40mg by mouth twice a day. Take KCl 20mEq once daily."
        missing = check_output_coverage(raw, output)
        assert missing == []

    def test_missing_value(self):
        raw = "Lasix 40mg PO BID, KCl 20mEq daily"
        output = "Take Lasix 40mg by mouth twice a day."
        missing = check_output_coverage(raw, output)
        assert any("20" in m for m in missing)

    def test_altered_value(self):
        """If a number is changed, the guardrail correctly flags it."""
        raw = "Metoprolol 50mg daily"
        output = "Take Metoprolol 500mg daily"  # Typo: 500 instead of 50
        missing = check_output_coverage(raw, output)
        # 50mg is NOT a substring of 500mg once normalized, so the
        # guardrail correctly catches this alteration
        assert len(missing) == 1
        assert "50mg" in missing

    def test_empty_note(self):
        missing = check_output_coverage("", "Some output text")
        assert missing == []

    def test_empty_output(self):
        raw = "Lasix 40mg"
        missing = check_output_coverage(raw, "")
        assert len(missing) > 0

    def test_spacing_difference_passes(self):
        """'40mg' in source should match '40 mg' in output."""
        raw = "Lasix 40mg PO BID"
        output = "Take Lasix 40 mg by mouth twice a day."
        assert check_output_coverage(raw, output) == []

    def test_partial_digit_collision_caught(self):
        """'5mg' must NOT match inside '25mg'."""
        raw = "Amlodipine 5mg daily"
        output = "Take Amlodipine 25mg daily"
        missing = check_output_coverage(raw, output)
        assert missing == ["5mg"]

    def test_trailing_digit_collision_caught(self):
        """Plain number '50' must NOT match inside '500'."""
        raw = "Target heart rate 50 bpm"
        output = "Target heart rate 500 bpm"
        missing = check_output_coverage(raw, output)
        assert missing == ["50 bpm"]

    def test_decimal_precision_collision_caught(self):
        """'1.5L' must NOT match '11.5L' or '1.55L'."""
        raw = "Fluid restriction: 1.5L/day"
        assert check_output_coverage(raw, "Limit fluids to 11.5L per day") == ["1.5L"]
        assert check_output_coverage(raw, "Limit fluids to 1.55L per day") == ["1.5L"]


# ── Run ───────────────────────────────────────────────────

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
