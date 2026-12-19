"""
extract_actions.py
------------------
Identify candidate repair action verbs in step text.

These are CANDIDATE extractions only. The original text_clean is preserved
so every match can be verified manually or by a downstream NLP model.
"""

import re
import logging
from typing import List, Dict

import pandas as pd

logger = logging.getLogger(__name__)

# Canonical action verbs for appliance repair
ACTION_VERBS = [
    "remove",
    "replace",
    "install",
    "reinstall",
    "disconnect",
    "reconnect",
    "connect",
    "clean",
    "test",
    "measure",
    "inspect",
    "repair",
    "open",
    "close",
    "check",
    "unplug",
    "plug",
    "tighten",
    "loosen",
    "press",
    "pull",
    "push",
    "lift",
    "lower",
    "slide",
    "insert",
    "detach",
    "attach",
    "lubricate",
    "dry",
    "rinse",
    "reset",
    "reboot",
    "reassemble",
    "disassemble",
    "unscrew",
    "screw",
    "pry",
    "solder",
    "desolder",
    "wrap",
    "unwrap",
    "discharge",
    "charge",
]

# Build a combined pattern: whole-word match, case-insensitive
_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(v) for v in ACTION_VERBS) + r")\b",
    re.IGNORECASE,
)


def extract_actions(text: str) -> List[str]:
    """
    Return a deduplicated list of candidate action verbs found in `text`.
    Preserves original casing as found in the text.
    """
    matches = _PATTERN.findall(text)
    seen, result = set(), []
    for m in matches:
        key = m.lower()
        if key not in seen:
            seen.add(key)
            result.append(m.lower())   # normalise to lowercase for consistency
    return result


def annotate_actions(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add a 'candidate_actions' column to the DataFrame.
    Original text columns are preserved unchanged.
    """
    df = df.copy()
    df["candidate_actions"] = df["text_clean"].apply(extract_actions)
    total_with_actions = (df["candidate_actions"].apply(len) > 0).sum()
    logger.info(
        "Steps with ≥1 candidate action verb: %d / %d",
        total_with_actions, len(df)
    )
    return df


def action_verb_stats(df: pd.DataFrame) -> Dict:
    """Return aggregate statistics on candidate action verb coverage."""
    from collections import Counter

    all_actions: List[str] = []
    for acts in df.get("candidate_actions", []):
        if isinstance(acts, list):
            all_actions.extend(acts)

    counter = Counter(all_actions)
    steps_with_actions = int((df["candidate_actions"].apply(len) > 0).sum())

    return {
        "steps_with_candidate_actions": steps_with_actions,
        "total_action_mentions": len(all_actions),
        "unique_action_verbs_found": len(counter),
        "top_10_action_verbs": counter.most_common(10),
    }

