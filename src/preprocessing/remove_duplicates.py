"""
remove_duplicates.py
--------------------
Duplicate detection and reporting for MyFixit step-level records.

Strategy:
- Exact duplicates  : same (doc_id, step_id, order, text_clean)
- Step-key dups     : same (doc_id, step_id) — step reused in same guide
- Title-based dups  : guides with identical titles (reported, NOT auto-removed)
- Cross-guide step  : same step_id across different guides (expected MyFixit behaviour)
"""

import logging
from collections import Counter
from typing import List, Dict, Tuple

import pandas as pd

logger = logging.getLogger(__name__)


def remove_exact_duplicates(df: pd.DataFrame) -> Tuple[pd.DataFrame, int]:
    """
    Remove rows that are exact duplicates on (doc_id, step_id, order, text_clean).
    Returns the deduplicated DataFrame and the count of removed rows.
    """
    before = len(df)
    df = df.drop_duplicates(
        subset=["doc_id", "step_id", "order", "text_clean"]
    ).reset_index(drop=True)
    removed = before - len(df)
    logger.info("Exact duplicates removed: %d", removed)
    return df, removed


def find_step_key_duplicates(df: pd.DataFrame) -> pd.DataFrame:
    """
    Find rows with duplicate (doc_id, step_id) within the same guide.
    These indicate a step appearing twice in one manual — may be a data issue.
    """
    dup_mask = df.duplicated(subset=["doc_id", "step_id"], keep=False)
    return df[dup_mask].copy()


def find_title_duplicates(guides: List[Dict]) -> List[Dict]:
    """
    Find guides with identical titles (case-insensitive).
    Returns a list of groups as dicts: {title, guide_ids, count}.
    Does NOT recommend removal — just flags for manual review.
    """
    title_map: Dict[str, List] = {}
    for g in guides:
        t = (g.get("Title") or "").strip().lower()
        gid = g.get("Guidid")
        title_map.setdefault(t, []).append(gid)

    duplicates = [
        {"title": t, "guide_ids": ids, "count": len(ids)}
        for t, ids in title_map.items()
        if len(ids) > 1
    ]
    logger.info("Title-based duplicate groups: %d", len(duplicates))
    return duplicates


def find_cross_guide_stepid_reuse(df: pd.DataFrame) -> Dict[int, List[int]]:
    """
    Find step_ids used in MORE THAN ONE guide (expected in MyFixit — shared steps).
    Returns {step_id: [guide_ids_using_it]}.
    """
    step_guide_map: Dict[int, set] = {}
    for _, row in df.iterrows():
        step_guide_map.setdefault(row["step_id"], set()).add(row["doc_id"])

    reused = {
        sid: sorted(gids)
        for sid, gids in step_guide_map.items()
        if len(gids) > 1
    }
    logger.info("Step IDs reused across different guides: %d", len(reused))
    return reused

