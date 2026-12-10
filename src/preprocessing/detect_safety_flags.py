"""
detect_safety_flags.py
-----------------------
Identify potentially safety-related repair steps by keyword matching.

Flags are CANDIDATES only. No step is classified as "safe" or "unsafe"
based solely on these matches. The original text is preserved for review.

Keywords trigger a flag when they indicate:
  - Electrical hazards (electrocution, live wire, voltage, high voltage)
  - Unplugging / power isolation instructions
  - Burn / fire / explosion hazards
  - Toxic / chemical hazards
  - Sharp component warnings
  - Specific safety imperatives (WARNING, DANGER, CAUTION)
"""

import re
import logging
from typing import List, Dict

import pandas as pd

logger = logging.getLogger(__name__)

# --- Keyword groups ---
SAFETY_PATTERNS = {
    "electrical_hazard": re.compile(
        r"\b(electrocution|electrocute|live\s+wire|live\s+electrical|high\s+voltage|"
        r"voltage|current|capacitor|discharge|short\s+circuit|shock)\b",
        re.IGNORECASE,
    ),
    "unplug_instruction": re.compile(
        r"\b(unplug|disconnect\s+power|power\s+off|turn\s+off|switch\s+off|"
        r"power\s+cord|power\s+supply)\b",
        re.IGNORECASE,
    ),
    "fire_burn_hazard": re.compile(
        r"\b(fire|burn|flame|molten|solder\s+iron|hot\s+air|overheating|overheat)\b",
        re.IGNORECASE,
    ),
    "chemical_hazard": re.compile(
        r"\b(toxic|hazardous|chemical|solvent|acid|corrosive|fumes|ventilation|"
        r"gloves|eye\s+protection|safety\s+glasses|respirator)\b",
        re.IGNORECASE,
    ),
    "explicit_warning": re.compile(
        r"\b(WARNING|DANGER|CAUTION|DO\s+NOT|NEVER|IMPORTANT|ALERT|NOTICE)\b",
        re.IGNORECASE,
    ),
    "sharp_mechanical": re.compile(
        r"\b(sharp|blade|razor|spring\s+loaded|spring-loaded|pinch|cut|laceration)\b",
        re.IGNORECASE,
    ),
}


def detect_safety_flags(text: str) -> List[str]:
    """
    Return a list of triggered safety keyword categories for `text`.
    Empty list means no safety keywords were detected.
    """
    triggered = []
    for category, pattern in SAFETY_PATTERNS.items():
        if pattern.search(text):
            triggered.append(category)
    return triggered


def annotate_safety(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add columns:
      'safety_flags'  : list of triggered safety categories
      'is_safety_step': True if at least one flag was triggered
    """
    df = df.copy()
    df["safety_flags"]   = df["text_clean"].apply(detect_safety_flags)
    df["is_safety_step"] = df["safety_flags"].apply(lambda f: len(f) > 0)

    flagged = int(df["is_safety_step"].sum())
    logger.info(
        "Steps with ≥1 safety flag: %d / %d", flagged, len(df)
    )
    return df


def safety_stats(df: pd.DataFrame) -> Dict:
    """Return aggregate statistics on safety flag coverage."""
    from collections import Counter

    all_flags: List[str] = []
    for flags in df.get("safety_flags", []):
        if isinstance(flags, list):
            all_flags.extend(flags)

    counter = Counter(all_flags)
    safety_steps = int(df.get("is_safety_step", pd.Series(dtype=bool)).sum())

    return {
        "steps_with_safety_flags": safety_steps,
        "flag_category_counts": dict(counter),
    }

