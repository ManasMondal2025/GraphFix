import json
from pathlib import Path

from src.evaluation.audit_manuals import audit


ROOT = Path(__file__).resolve().parents[1]


def test_audit_keeps_verified_flags_separate_from_review_candidates():
    metadata = json.loads((ROOT / "data/vector_dataset/chunks_metadata.json").read_text(encoding="utf-8"))
    flags = json.loads((ROOT / "data/evaluation/source_quality_flags.json").read_text(encoding="utf-8"))
    report, registry = audit(metadata, flags)
    assert report["manual_count"] == 609
    assert report["step_count"] == 5064
    assert report["quality_flagged_steps"] == ["STEP_4913_22711"]
    assert "STEP_4913_22711" in report["meter_interpretation_review_candidates"]
    assert registry["4913"]["review_status"] == "review_needed"
    assert registry["4913"]["model_label_from_category"] == "Starbucks Barista"
    assert set(report["suspected_model_code_conflicts"]) == {
        "100177", "100179", "103686", "68055", "99943"}
    assert registry["100177"]["review_status"] == "model_conflict_candidate"
    assert registry["100177"]["model_compatibility_status"] == "conflicting_codes_needs_review"
