"""
generate_statistics.py
----------------------
Compute comprehensive statistics for the processed MyFixit dataset.
"""

import json
import logging
from collections import Counter
from typing import Dict, List, Any

import pandas as pd

logger = logging.getLogger(__name__)


def compute_statistics(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Generate full statistics for the processed step-level DataFrame.
    """
    stats: Dict[str, Any] = {}

    # --- basic counts ---
    stats["total_manuals"] = int(df["doc_id"].nunique())
    stats["total_steps"]   = int(len(df))
    stats["unique_categories"] = int(df["category"].nunique())
    stats["unique_subjects"] = int(df[df["subject"].str.strip() != ""]["subject"].nunique())

    # --- missing values per column ---
    missing = {}
    for col in df.columns:
        if df[col].dtype == object:
            m = int((df[col].isna() | (df[col].astype(str).str.strip() == "")).sum())
        else:
            m = int(df[col].isna().sum())
        if m > 0:
            missing[col] = m
    stats["missing_values_by_column"] = missing

    # --- duplicate records ---
    stats["exact_duplicate_rows"] = int(
        df.duplicated(subset=["doc_id", "step_id", "order", "text_clean"]).sum()
    )
    stats["duplicate_doc_step_pairs"] = int(
        df.duplicated(subset=["doc_id", "step_id"]).sum()
    )

    # --- steps per manual ---
    steps_per_manual = df.groupby("doc_id").size()
    stats["steps_per_manual"] = {
        "min": int(steps_per_manual.min()),
        "max": int(steps_per_manual.max()),
        "mean": round(float(steps_per_manual.mean()), 2),
        "median": float(steps_per_manual.median()),
    }

    # --- tool statistics ---
    if "tools_extracted" in df.columns:
        all_tools = []
        for tools in df["tools_extracted"]:
            if isinstance(tools, list):
                all_tools.extend([t.lower() for t in tools if t])
        stats["total_tool_mentions"] = len(all_tools)
        stats["unique_tools"] = len(set(all_tools))
        stats["steps_with_extracted_tools"] = int(
            df["tools_extracted"].apply(lambda t: len(t) > 0 if isinstance(t, list) else bool(t)).sum()
        )

    # --- toolbox statistics ---
    if "toolbox" in df.columns:
        all_toolbox = []
        for tb in df["toolbox"]:
            if isinstance(tb, list):
                all_toolbox.extend([t.lower() for t in tb if t])
        stats["total_toolbox_mentions"] = len(all_toolbox)
        stats["unique_toolbox_items"] = len(set(all_toolbox))

    # --- candidate action verbs ---
    if "candidate_actions" in df.columns:
        all_actions = []
        for acts in df["candidate_actions"]:
            if isinstance(acts, list):
                all_actions.extend(acts)
        stats["total_candidate_action_mentions"] = len(all_actions)
        stats["steps_with_candidate_actions"] = int(
            df["candidate_actions"].apply(lambda a: len(a) > 0 if isinstance(a, list) else False).sum()
        )
        c = Counter(all_actions)
        stats["top_action_verbs"] = c.most_common(15)

    # --- candidate error codes ---
    if "candidate_error_codes" in df.columns:
        all_codes = []
        for codes in df["candidate_error_codes"]:
            if isinstance(codes, list):
                all_codes.extend(codes)
        stats["total_candidate_error_code_mentions"] = len(all_codes)
        stats["steps_with_candidate_error_codes"] = int(
            df["candidate_error_codes"].apply(lambda c: len(c) > 0 if isinstance(c, list) else False).sum()
        )
        cc = Counter(all_codes)
        stats["top_error_codes"] = cc.most_common(20)

    # --- safety flags ---
    if "is_safety_step" in df.columns:
        stats["steps_with_safety_flags"] = int(df["is_safety_step"].sum())
        if "safety_flags" in df.columns:
            all_flags = []
            for flags in df["safety_flags"]:
                if isinstance(flags, list):
                    all_flags.extend(flags)
            fc = Counter(all_flags)
            stats["safety_flag_category_counts"] = dict(fc)

    # --- text length statistics ---
    df["_text_len"] = df["text_clean"].apply(lambda t: len(t) if isinstance(t, str) else 0)
    stats["step_text_length"] = {
        "min_chars": int(df["_text_len"].min()),
        "max_chars": int(df["_text_len"].max()),
        "mean_chars": round(float(df["_text_len"].mean()), 1),
    }
    df.drop(columns=["_text_len"], inplace=True)

    # --- top categories ---
    top_cats = df.groupby("category")["step_id"].count().sort_values(ascending=False).head(10)
    stats["top_10_categories_by_steps"] = {k: int(v) for k, v in top_cats.items()}

    return stats

