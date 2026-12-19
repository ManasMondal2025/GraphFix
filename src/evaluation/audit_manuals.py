"""Audit source completeness and queue suspicious excerpts for human review.

This is a screening audit. Pattern matches are review candidates, not findings
that a manual is wrong or that a procedure is safe.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MODEL_TOKEN = re.compile(r"\b(?=[a-z0-9-]*\d)[a-z0-9][a-z0-9-]{2,}\b", re.I)
ELECTRICAL = re.compile(r"\b(?:live voltage|mains|capacitor|solder|electrocution|electric shock)\b", re.I)
METER_AMBIGUITY = re.compile(r"(?:\b0\b|\bzero\b).{0,35}(?:\bopen\b|\bcontinuity\b)|"
                             r"\bopen\b.{0,35}(?:\b0\b|\bzero\b)", re.I)


def audit(metadata: dict, quality_flags: dict) -> tuple[dict, dict]:
    manuals = defaultdict(list)
    missing = defaultdict(list)
    electrical = []
    meter_review = []
    orders = defaultdict(list)
    for step_id, info in metadata.items():
        doc_id = str(info["doc_id"])
        manuals[doc_id].append((step_id, info))
        orders[(doc_id, int(info["order"]))].append(step_id)
        for field in ("title", "category", "text_clean", "source_url"):
            if not str(info.get(field, "")).strip():
                missing[field].append(step_id)
        if ELECTRICAL.search(info["text_clean"]):
            electrical.append(step_id)
        if METER_AMBIGUITY.search(info["text_clean"]):
            meter_review.append(step_id)

    registry = {}
    title_model_review = []
    model_conflicts = []
    for doc_id, steps in sorted(manuals.items()):
        info = steps[0][1]
        category_models = sorted(set(MODEL_TOKEN.findall(info["category"].lower())))
        title_models = set(MODEL_TOKEN.findall(info["title"].lower()))
        model_gap = bool(category_models and not set(category_models).intersection(title_models))
        if model_gap:
            title_model_review.append(doc_id)
        title_codes = set(re.findall(r"\d{2,}", info["title"]))
        category_codes = set(re.findall(r"\d{2,}", info["category"]))
        conflict = bool(title_codes and category_codes and
                        title_codes.isdisjoint(category_codes))
        if conflict:
            model_conflicts.append(doc_id)
        flagged = [step_id for step_id, _ in steps if step_id in quality_flags]
        registry[doc_id] = {
            "title": info["title"], "model_label_from_category": info["category"],
            "model_identifiers_from_category": category_models,
            "model_identifiers_in_title": sorted(title_models),
            "source_url": info["source_url"], "step_count": len(steps),
            "flagged_steps": flagged,
            "model_compatibility_status": ("conflicting_codes_needs_review" if conflict else
                                           "title_match_needs_review" if model_gap else
                                           "unverified"),
            "review_status": ("model_conflict_candidate" if conflict else
                              "review_needed" if flagged or model_gap else "unreviewed"),
        }

    report = {
        "manual_count": len(manuals), "step_count": len(metadata),
        "quality_flagged_steps": sorted(quality_flags),
        "missing_fields": {field: sorted(ids) for field, ids in missing.items()},
        "duplicate_step_orders": {f"{doc}:{order}": ids for (doc, order), ids in orders.items()
                                  if len(ids) > 1},
        "electrical_hazard_review_candidates": sorted(electrical),
        "meter_interpretation_review_candidates": sorted(meter_review),
        "category_model_missing_from_title_review": sorted(title_model_review),
        "suspected_model_code_conflicts": sorted(model_conflicts),
        "limitations": "Automated flags are review candidates. Source accuracy, model "
                       "compatibility, and electrical safety require human verification.",
    }
    return report, registry


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path,
                        default=ROOT / "data/reports/manual_audit.json")
    args = parser.parse_args()
    metadata = json.loads((ROOT / "data/vector_dataset/chunks_metadata.json").read_text(encoding="utf-8"))
    flags = json.loads((ROOT / "data/evaluation/source_quality_flags.json").read_text(encoding="utf-8"))
    report, registry = audit(metadata, flags)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    registry_path = ROOT / "data/evaluation/manual_registry.json"
    registry_path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    lines = ["# Manual screening audit", "",
             f"Manuals: **{report['manual_count']}** · Steps: **{report['step_count']}**", "",
             "| Check | Count |", "|---|---:|",
             f"| Known disputed steps | {len(report['quality_flagged_steps'])} |",
             f"| Missing required fields | {sum(map(len, report['missing_fields'].values()))} |",
             f"| Duplicate source orders | {len(report['duplicate_step_orders'])} |",
             f"| Electrical hazard review candidates | {len(report['electrical_hazard_review_candidates'])} |",
             f"| Meter interpretation review candidates | {len(report['meter_interpretation_review_candidates'])} |",
             f"| Category model absent from title | {len(report['category_model_missing_from_title_review'])} |",
             f"| Distinct title/category model codes | {len(report['suspected_model_code_conflicts'])} |",
             "", report["limitations"], "",
             "The [manual registry](../evaluation/manual_registry.json) records each guide's "
             "category model label and review status. A title mismatch is a queue for review, "
             "not proof of incompatibility.", ""]
    args.output.with_suffix(".md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"manuals": report["manual_count"], "steps": report["step_count"],
                      "flagged": len(report["quality_flagged_steps"]),
                      "model_review": len(report["category_model_missing_from_title_review"])},
                     indent=2))


if __name__ == "__main__":
    main()
