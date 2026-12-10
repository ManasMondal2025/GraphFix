"""
load_data.py
------------
Loads the MyFixit Appliance.json (JSON Lines format) into a list of raw guide dicts.
"""

import json
import logging
from pathlib import Path
from typing import List, Dict, Tuple

logger = logging.getLogger(__name__)


def load_appliance_jsonl(path: str) -> Tuple[List[Dict], List[Tuple[int, str]]]:
    """
    Read the MyFixit Appliance.json file (JSON Lines, one guide per line).

    Returns
    -------
    guides : list of dict
        Successfully parsed guide records.
    bad_lines : list of (line_num, error_msg)
        Lines that failed to parse.
    """
    guides = []
    bad_lines = []

    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Dataset file not found: {path}")

    with open(file_path, "r", encoding="utf-8") as f:
        for line_num, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                guides.append(json.loads(line))
            except json.JSONDecodeError as e:
                bad_lines.append((line_num, str(e)))
                logger.warning("Malformed JSON on line %d: %s", line_num, e)

    logger.info("Loaded %d guides, %d bad lines", len(guides), len(bad_lines))
    return guides, bad_lines


def profile_guides(guides: List[Dict]) -> Dict:
    """Return a quick structural profile of the loaded guides."""
    n_guides = len(guides)
    n_steps = sum(len(g.get("Steps", [])) for g in guides)
    step_counts = [len(g.get("Steps", [])) for g in guides]

    missing_required = {
        field: sum(1 for g in guides if not g.get(field))
        for field in ["Title", "Category", "Guidid", "Url", "Steps"]
    }
    empty_subject = sum(1 for g in guides if not g.get("Subject"))

    return {
        "total_guides": n_guides,
        "total_steps": n_steps,
        "steps_min": min(step_counts) if step_counts else 0,
        "steps_max": max(step_counts) if step_counts else 0,
        "steps_avg": round(sum(step_counts) / n_guides, 2) if n_guides else 0,
        "missing_required_fields": missing_required,
        "guides_with_empty_subject": empty_subject,
    }

