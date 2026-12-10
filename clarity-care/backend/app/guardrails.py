"""Clarity Care – deterministic guardrails for zero-omission validation.

Extracts every number-with-unit token from the raw note and verifies
each appears in the generated output.  Returns a list of missing values.
"""

from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)


# Pattern captures numbers (integers, decimals, ranges like 5-7) optionally
# followed by a unit.  Units include mg, mEq, mL, L, g, kg, lb, mcg, units,
# tabs, capsules, %, mmHg, bpm, etc.
_NUM_UNIT_RE = re.compile(
    r"""
    (?<![a-zA-Z])               # not preceded by a letter
    (\d+(?:\.\d+)?               # integer or decimal
      (?:\s*[-–—]\s*\d+(?:\.\d+)?)? # optional range (e.g. 5-7)
    )
    \s*
    (                            # optional unit
      mg|mEq|meq|mL|ml|L|g|kg|lb|lbs|mcg|µg|
      units?|tabs?|tablets?|capsules?|caps?|
      %|mmHg|bpm|beats|breaths|
      hours?|hrs?|days?|weeks?|months?|
      times?|x|cc|IU|iu|
      mmol|mg\/dL|mg\/dl|mEq\/L|meq\/l|
      inches?|in|cm|mm|oz|fl\s?oz
    )?
    (?![a-zA-Z])                 # not followed by a letter
    """,
    re.VERBOSE | re.IGNORECASE,
)


def extract_numeric_tokens(text: str) -> list[str]:
    """Extract all number(+unit) tokens from text.

    Returns deduplicated list preserving first-seen order.
    Examples: '40mg' → ['40mg'], '5 - 7 days' → ['5 - 7 days'], '1.5 L' → ['1.5 L']
    """
    tokens: list[str] = []
    seen: set[str] = set()

    for match in _NUM_UNIT_RE.finditer(text):
        raw = match.group(0).strip()
        if not raw:
            continue
        # Normalise whitespace for comparison
        key = re.sub(r"\s+", "", raw).lower()
        if key not in seen:
            seen.add(key)
            tokens.append(raw)

    return tokens


def _normalize(value: str) -> str:
    """Normalize a value for comparison: lowercase, strip whitespace."""
    return re.sub(r"\s+", "", value).lower()


def _is_token_present(token_norm: str, output_normalized: str) -> bool:
    """Check whether a normalized token appears in output without partial-digit collisions.

    Prevents e.g. '5mg' from matching inside '25mg' or '50' inside '500'.
    """
    pattern = rf"(?<![\d.]){re.escape(token_norm)}(?![\d.])"
    return re.search(pattern, output_normalized) is not None


def check_output_coverage(raw_note: str, generated_output: str) -> list[str]:
    """Compare numeric tokens from raw_note against generated_output.

    Returns a list of tokens from the raw note that are MISSING from
    the generated output.
    """
    source_tokens = extract_numeric_tokens(raw_note)
    output_normalized = _normalize(generated_output)

    missing: list[str] = []
    for token in source_tokens:
        token_norm = _normalize(token)
        if not _is_token_present(token_norm, output_normalized):
            missing.append(token)

    if missing:
        logger.warning("Guardrail detected %d missing token(s): %s", len(missing), missing)
    else:
        logger.debug("Guardrail check passed: all %d source token(s) covered.", len(source_tokens))

    return missing
