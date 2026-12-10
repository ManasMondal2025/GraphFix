"""
run_preprocessing.py
--------------------
Master preprocessing pipeline for the MyFixit Appliance repair dataset.

Usage:
    python src/preprocessing/run_preprocessing.py

This script:
  1. Loads the raw Appliance.json (JSONL)
  2. Extracts and cleans step-level records
  3. Removes exact duplicates
  4. Annotates candidate actions, error codes, safety flags
  5. Validates the processed data
  6. Saves all outputs to data/processed/
  7. Generates reports to data/reports/
"""

import json
import logging
import os
import sys
import shutil
from datetime import datetime
from pathlib import Path

import pandas as pd

# Allow imports from this directory regardless of CWD
_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

from load_data        import load_appliance_jsonl, profile_guides
from extract_steps    import extract_steps
from remove_duplicates import (
    remove_exact_duplicates,
    find_step_key_duplicates,
    find_title_duplicates,
    find_cross_guide_stepid_reuse,
)
from extract_actions    import annotate_actions, action_verb_stats
from extract_error_codes import annotate_error_codes, error_code_stats
from detect_safety_flags import annotate_safety, safety_stats
from validate_data       import validate_dataframe, validate_csv_json_consistency
from generate_statistics import compute_statistics

# ─────────────────────────── configuration ───────────────────────────────────

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

RAW_DATA_PATH = (
    PROJECT_ROOT
    / "MyFixit-Dataset-master"
    / "MyFixit-Dataset-master"
    / "jsons"
    / "Appliance.json"
)

PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
REPORTS_DIR   = PROJECT_ROOT / "data" / "reports"
BACKUPS_DIR   = PROJECT_ROOT / "data" / "backups"

CLEAN_CSV       = PROCESSED_DIR / "appliance_repair_steps_clean.csv"
CLEAN_JSON      = PROCESSED_DIR / "appliance_repair_steps_clean.json"
VALIDATED_CSV   = PROCESSED_DIR / "appliance_repair_steps_validated.csv"
VALIDATED_JSON  = PROCESSED_DIR / "appliance_repair_steps_validated.json"
STATS_JSON      = PROCESSED_DIR / "preprocessing_statistics.json"
QUALITY_JSON    = PROCESSED_DIR / "data_quality_report.json"

LOG_FILE        = REPORTS_DIR / "preprocessing_run.log"

# ─────────────────────────── logging setup ────────────────────────────────────

def setup_logging():
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
        ],
    )

# ─────────────────────────── helpers ─────────────────────────────────────────

def _serialise(obj):
    """JSON-serialisable coercion for numpy/pandas types."""
    if hasattr(obj, "item"):      # numpy scalar
        return obj.item()
    if hasattr(obj, "tolist"):    # numpy array
        return obj.tolist()
    raise TypeError(type(obj))


def save_json(obj, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, default=_serialise)


def backup_existing(path: Path):
    """Move an existing file to data/backups/ before overwriting."""
    if path.exists():
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = BACKUPS_DIR / f"{path.stem}_{ts}{path.suffix}"
        shutil.move(str(path), str(dest))
        logging.getLogger(__name__).info("Backed up %s -> %s", path.name, dest.name)


def df_to_json_records(df: pd.DataFrame) -> list:
    """Convert DataFrame to list-of-dicts with Python-native types."""
    records = []
    for row in df.to_dict(orient="records"):
        clean = {}
        for k, v in row.items():
            if pd.isna(v) if not isinstance(v, (list, dict)) else False:
                clean[k] = None
            elif isinstance(v, (int, float)) and hasattr(v, "item"):
                clean[k] = v.item()
            else:
                clean[k] = v
        records.append(clean)
    return records


# ─────────────────────────── pipeline steps ──────────────────────────────────

def step1_load(logger):
    logger.info("=" * 60)
    logger.info("STEP 1: Loading raw data from %s", RAW_DATA_PATH)
    guides, bad_lines = load_appliance_jsonl(str(RAW_DATA_PATH))
    profile = profile_guides(guides)
    logger.info("Profile: %s", profile)
    if bad_lines:
        logger.warning("Malformed lines: %s", bad_lines[:5])
    return guides, profile


def step2_extract(guides, logger):
    logger.info("=" * 60)
    logger.info("STEP 2: Extracting and cleaning step-level records")
    records, skipped_guides, skipped_steps = extract_steps(guides)
    df = pd.DataFrame(records)

    # Enforce sort order: guide -> step order
    df = df.sort_values(["doc_id", "order"]).reset_index(drop=True)
    logger.info(
        "DataFrame shape after extraction: %s  (skipped guides=%d, steps=%d)",
        df.shape, skipped_guides, skipped_steps
    )
    return df, skipped_guides, skipped_steps


def step3_deduplicate(df, guides, logger):
    logger.info("=" * 60)
    logger.info("STEP 3: Duplicate detection and removal")
    df, exact_removed = remove_exact_duplicates(df)

    dup_step_keys = find_step_key_duplicates(df)
    title_dups    = find_title_duplicates(guides)
    cross_guide   = find_cross_guide_stepid_reuse(df)

    logger.info("Exact duplicates removed     : %d", exact_removed)
    logger.info("Duplicate (doc_id, step_id)  : %d rows", len(dup_step_keys))
    logger.info("Title-based dup groups       : %d  (not auto-removed)", len(title_dups))
    logger.info("Cross-guide step_id reuse    : %d  (expected behaviour)", len(cross_guide))

    return df, {
        "exact_duplicates_removed": exact_removed,
        "step_key_duplicates": len(dup_step_keys),
        "title_duplicate_groups": title_dups,
        "cross_guide_step_reuse_count": len(cross_guide),
    }


def step4_annotate(df, logger):
    logger.info("=" * 60)
    logger.info("STEP 4: Annotating candidate actions, error codes, safety flags")
    df = annotate_actions(df)
    df = annotate_error_codes(df)
    df = annotate_safety(df)
    logger.info("Annotation complete")
    return df


def step5_save_clean(df, logger):
    """Save the clean (but not fully-validated) outputs."""
    logger.info("=" * 60)
    logger.info("STEP 5: Saving clean outputs")

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    backup_existing(CLEAN_CSV)
    backup_existing(CLEAN_JSON)

    # Columns for the clean files (matches Week 2 schema + new fields)
    # Keep list-type columns serialised as lists in JSON,
    # semicolon-joined in CSV for interoperability
    list_cols = ["toolbox", "tools_extracted", "candidate_actions",
                 "candidate_error_codes", "safety_flags", "ancestors"]

    # --- CSV ---
    df_csv = df.copy()
    for col in list_cols:
        if col in df_csv.columns:
            df_csv[col] = df_csv[col].apply(
                lambda v: "; ".join(v) if isinstance(v, list) else (v or "")
            )
    df_csv["is_safety_step"] = df_csv["is_safety_step"].astype(bool)
    df_csv.to_csv(CLEAN_CSV, index=False, encoding="utf-8")
    logger.info("Saved clean CSV: %s  (%d rows)", CLEAN_CSV, len(df_csv))

    # --- JSON ---
    records = df_to_json_records(df)
    save_json(records, CLEAN_JSON)
    logger.info("Saved clean JSON: %s  (%d records)", CLEAN_JSON, len(records))

    return df_csv


def step6_validate(df, guides, source_step_count, dup_report, logger):
    """Validate the processed dataset and generate quality reports."""
    logger.info("=" * 60)
    logger.info("STEP 6: Validating data quality")

    source_guide_ids = {g["Guidid"] for g in guides}
    val_result = validate_dataframe(
        df,
        source_guide_ids=source_guide_ids,
        source_step_count=source_step_count,
    )

    csv_json_check = validate_csv_json_consistency(str(CLEAN_CSV), str(CLEAN_JSON))

    if val_result["passed"]:
        logger.info("Validation PASSED — no critical issues found")
    else:
        logger.warning("Validation ISSUES: %s", val_result["issues"])
    logger.info("CSV/JSON consistent: %s", csv_json_check["consistent"])

    quality_report = {
        "generated_at": datetime.now().isoformat(),
        "validation_result": val_result,
        "csv_json_consistency": csv_json_check,
        "duplicate_analysis": dup_report,
    }
    return quality_report


def step7_save_validated(df, logger):
    """Save the validated outputs."""
    logger.info("=" * 60)
    logger.info("STEP 7: Saving validated outputs")

    backup_existing(VALIDATED_CSV)
    backup_existing(VALIDATED_JSON)

    list_cols = ["toolbox", "tools_extracted", "candidate_actions",
                 "candidate_error_codes", "safety_flags", "ancestors"]

    # --- Validated CSV ---
    df_val_csv = df.copy()
    for col in list_cols:
        if col in df_val_csv.columns:
            df_val_csv[col] = df_val_csv[col].apply(
                lambda v: "; ".join(v) if isinstance(v, list) else (v or "")
            )
    df_val_csv.to_csv(VALIDATED_CSV, index=False, encoding="utf-8")
    logger.info("Saved validated CSV: %s  (%d rows)", VALIDATED_CSV, len(df_val_csv))

    # --- Validated JSON ---
    records = df_to_json_records(df)
    save_json(records, VALIDATED_JSON)
    logger.info("Saved validated JSON: %s  (%d records)", VALIDATED_JSON, len(records))


def step8_statistics(df, source_profile, logger):
    """Compute and save preprocessing statistics."""
    logger.info("=" * 60)
    logger.info("STEP 8: Computing and saving statistics")

    stats = compute_statistics(df)
    stats["source_profile"] = source_profile
    stats["generated_at"] = datetime.now().isoformat()

    save_json(stats, STATS_JSON)
    logger.info("Saved statistics: %s", STATS_JSON)
    return stats


# ─────────────────────────── main ────────────────────────────────────────────

def main():
    setup_logging()
    logger = logging.getLogger("run_preprocessing")
    start = datetime.now()
    logger.info("Pipeline started at %s", start.isoformat())
    logger.info("Project root: %s", PROJECT_ROOT)

    # Step 1 — Load
    guides, source_profile = step1_load(logger)
    source_step_count = source_profile["total_steps"]

    # Step 2 — Extract & clean
    df, skipped_guides, skipped_steps = step2_extract(guides, logger)

    # Step 3 — Deduplicate
    df, dup_report = step3_deduplicate(df, guides, logger)

    # Step 4 — Annotate
    df = step4_annotate(df, logger)

    # Step 5 — Save clean outputs
    step5_save_clean(df, logger)

    # Step 6 — Validate
    quality_report = step6_validate(
        df, guides, source_step_count, dup_report, logger
    )
    save_json(quality_report, QUALITY_JSON)
    logger.info("Saved quality report: %s", QUALITY_JSON)

    # Step 7 — Save validated outputs
    step7_save_validated(df, logger)

    # Step 8 — Statistics
    stats = step8_statistics(df, source_profile, logger)

    # ─── Summary ───────────────────────────────────────────────────────────
    duration = (datetime.now() - start).total_seconds()
    logger.info("=" * 60)
    logger.info("PIPELINE COMPLETE  (%.1f s)", duration)
    logger.info("  Manuals  : %d", stats["total_manuals"])
    logger.info("  Steps    : %d", stats["total_steps"])
    logger.info("  Categories: %d", stats["unique_categories"])
    logger.info("  Steps w/ tools       : %s", stats.get("steps_with_extracted_tools", "N/A"))
    logger.info("  Steps w/ actions     : %s", stats.get("steps_with_candidate_actions", "N/A"))
    logger.info("  Steps w/ error codes : %s", stats.get("steps_with_candidate_error_codes", "N/A"))
    logger.info("  Steps w/ safety flags: %s", stats.get("steps_with_safety_flags", "N/A"))
    logger.info("  Validation passed    : %s", quality_report["validation_result"]["passed"])
    logger.info("=" * 60)
    logger.info("Outputs:")
    for p in [CLEAN_CSV, CLEAN_JSON, VALIDATED_CSV, VALIDATED_JSON, STATS_JSON, QUALITY_JSON]:
        if p.exists():
            logger.info("  ✓  %s", p.relative_to(PROJECT_ROOT))
        else:
            logger.warning("  ✗  MISSING: %s", p.relative_to(PROJECT_ROOT))

    print("\n✅  Preprocessing pipeline complete.")
    print(f"   Run summary saved to: {REPORTS_DIR / 'preprocessing_run.log'}")


if __name__ == "__main__":
    main()

