"""
validate_data.py
----------------
Automated data quality validation for the processed step-level DataFrame.

Checks:
  1. Missing doc_id (manual ID)
  2. Missing step_id
  3. Empty text_clean (repair instruction)
  4. Duplicate (doc_id, step_id) combinations
  5. Invalid step order (non-integer or negative)
  6. Missing URL
  7. Missing category or subject
  8. Incorrect data types for key columns
  9. CSV and JSON record count consistency
  10. Unexpected record loss vs. source
  11. Broken manual-to-step relationships (steps that reference a non-existent guide)
"""

import json
import logging
from pathlib import Path
from typing import Dict, List

import pandas as pd

logger = logging.getLogger(__name__)


def validate_dataframe(
    df: pd.DataFrame,
    source_guide_ids: set = None,
    source_step_count: int = None,
) -> Dict:
    """
    Run all validation checks on the processed DataFrame.

    Parameters
    ----------
    df              : processed step-level DataFrame
    source_guide_ids: set of Guidid values from the raw source (for relationship check)
    source_step_count: total steps in the raw source (for loss check)

    Returns
    -------
    report : dict containing check results and issue details
    """
    issues = {}
    warnings = {}

    # 1. Missing doc_id
    missing_doc_id = df["doc_id"].isna().sum()
    if missing_doc_id:
        issues["missing_doc_id"] = int(missing_doc_id)

    # 2. Missing step_id
    missing_step_id = df["step_id"].isna().sum()
    if missing_step_id:
        issues["missing_step_id"] = int(missing_step_id)

    # 3. Empty text_clean
    empty_text = (df["text_clean"].isna() | (df["text_clean"].str.strip() == "")).sum()
    if empty_text:
        issues["empty_text_clean"] = int(empty_text)

    # 4. Duplicate (doc_id, step_id)
    dup_step_keys = df.duplicated(subset=["doc_id", "step_id"]).sum()
    if dup_step_keys:
        issues["duplicate_doc_step_pairs"] = int(dup_step_keys)

    # 5. Invalid order (negative or non-integer after coercion)
    if "order" in df.columns:
        order_numeric = pd.to_numeric(df["order"], errors="coerce")
        invalid_order = (order_numeric.isna() | (order_numeric < 0)).sum()
        if invalid_order:
            issues["invalid_step_order"] = int(invalid_order)

    # 6. Missing URL
    missing_url = (df["url"].isna() | (df["url"].str.strip() == "")).sum()
    if missing_url:
        issues["missing_url"] = int(missing_url)

    # 7. Missing category
    missing_category = (df["category"].isna() | (df["category"].str.strip() == "")).sum()
    if missing_category:
        issues["missing_category"] = int(missing_category)

    # Missing subject (optional — warning, not error)
    missing_subject = (df["subject"].isna() | (df["subject"].str.strip() == "")).sum()
    if missing_subject:
        warnings["missing_subject_optional"] = int(missing_subject)

    # 8. Data type checks
    type_issues = {}
    for col, expected in [("doc_id", "int"), ("step_id", "int"), ("order", "int")]:
        if col in df.columns:
            if not pd.api.types.is_integer_dtype(df[col]):
                type_issues[col] = str(df[col].dtype)
    if type_issues:
        issues["incorrect_dtypes"] = type_issues

    # 10. Unexpected record loss vs. source
    if source_step_count is not None:
        lost = source_step_count - len(df)
        if lost < 0:
            issues["unexpected_record_gain"] = abs(int(lost))
        elif lost > 0:
            warnings["records_lost_vs_source"] = int(lost)

    # 11. Broken manual-to-step relationships
    if source_guide_ids is not None:
        orphan_steps = ~df["doc_id"].isin(source_guide_ids)
        if orphan_steps.sum():
            issues["orphan_steps_unknown_guide"] = int(orphan_steps.sum())

    return {
        "total_rows": len(df),
        "total_unique_guides": int(df["doc_id"].nunique()),
        "issues": issues,
        "warnings": warnings,
        "passed": len(issues) == 0,
    }


def validate_csv_json_consistency(csv_path: str, json_path: str) -> Dict:
    """
    Check that CSV and JSON outputs have the same number of records
    and the same column sets.
    """
    result = {"consistent": True, "issues": []}

    df_csv = pd.read_csv(csv_path)

    with open(json_path, "r", encoding="utf-8") as f:
        json_data = json.load(f)

    csv_rows = len(df_csv)
    json_rows = len(json_data)

    if csv_rows != json_rows:
        result["consistent"] = False
        result["issues"].append(
            f"Row count mismatch: CSV={csv_rows}, JSON={json_rows}"
        )

    csv_cols = set(df_csv.columns)
    json_cols = set(json_data[0].keys()) if json_data else set()

    # JSON may have list-type columns that differ from CSV's serialised versions
    # Check that the logical column sets overlap
    missing_in_json = csv_cols - json_cols
    missing_in_csv  = json_cols - csv_cols
    if missing_in_json:
        result["issues"].append(f"Columns in CSV but not JSON: {missing_in_json}")
    if missing_in_csv:
        result["issues"].append(f"Columns in JSON but not CSV: {missing_in_csv}")

    result["csv_rows"] = csv_rows
    result["json_rows"] = json_rows
    result["csv_columns"] = sorted(csv_cols)
    result["json_columns"] = sorted(json_cols)
    return result

