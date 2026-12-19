"""
extract_error_codes.py
----------------------
Identify candidate error codes in repair step text.

Uses conservative regex patterns. Results are CANDIDATES only —
the original text is preserved for manual or downstream verification.

Patterns targeted:
  - F-DL, F11, F5E1 style washer/dryer codes
  - E1, E01, E-01 style appliance codes
  - ERR followed by alphanumeric
  - "Error Code:" followed by identifier
  - OE, UE, LE, dE style LG/Samsung codes
  - Fault: / Error: / Code: prefixes
"""

import re
import logging
from typing import List, Dict

import pandas as pd

logger = logging.getLogger(__name__)

# --- compiled patterns ---
ERROR_CODE_PATTERNS = [
    # F-DL, F11, F-11, F5E1 — common washer/dryer codes
    re.compile(r"\bF[-]?[A-Z0-9]{1,4}\b"),
    # E followed by digits: E1, E01, E001
    re.compile(r"\bE[-]?[0-9]{1,3}\b"),
    # ERR followed by alphanumeric
    re.compile(r"\bERR\s*[A-Z0-9]{1,4}\b", re.IGNORECASE),
    # Error Code: X or Error: X
    re.compile(r"\berror\s+code\s*[:\-]?\s*[A-Z0-9]{1,6}\b", re.IGNORECASE),
    # OE, UE, LE, dE, nE, SE, tE — single/two-letter LG/Samsung codes
    re.compile(r"\b(?:OE|UE|LE|dE|nE|SE|tE|HE|CE|FE|PE|IE|DE)\b"),
    # Fault code: X or Fault: X
    re.compile(r"\bfault\s*(?:code)?\s*[:\-]?\s*[A-Z0-9]{1,6}\b", re.IGNORECASE),
    # Codes like C1, C01, C-01
    re.compile(r"\bC[-]?[0-9]{1,3}\b"),
    # PF (power failure), OP (open door) style codes
    re.compile(r"\b(?:PF|OP|LO|HI|HC|DR)\b"),
]


def extract_error_codes(text: str) -> List[str]:
    """
    Return a deduplicated list of candidate error code strings found in `text`.
    """
    found = set()
    for pattern in ERROR_CODE_PATTERNS:
        for m in pattern.finditer(text):
            found.add(m.group().strip())
    return sorted(found)


def annotate_error_codes(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add a 'candidate_error_codes' column to the DataFrame.
    Original text columns are preserved unchanged.
    """
    df = df.copy()
    df["candidate_error_codes"] = df["text_clean"].apply(extract_error_codes)
    steps_with_codes = (df["candidate_error_codes"].apply(len) > 0).sum()
    logger.info(
        "Steps with ≥1 candidate error code: %d / %d",
        steps_with_codes, len(df)
    )
    return df


def error_code_stats(df: pd.DataFrame) -> Dict:
    """Return aggregate statistics on candidate error code coverage."""
    from collections import Counter

    all_codes: List[str] = []
    for codes in df.get("candidate_error_codes", []):
        if isinstance(codes, list):
            all_codes.extend(codes)

    counter = Counter(all_codes)
    steps_with_codes = int((df["candidate_error_codes"].apply(len) > 0).sum())

    return {
        "steps_with_candidate_error_codes": steps_with_codes,
        "total_error_code_mentions": len(all_codes),
        "unique_error_codes_found": len(counter),
        "top_20_error_codes": counter.most_common(20),
    }

