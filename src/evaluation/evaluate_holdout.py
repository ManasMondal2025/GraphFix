"""Run new device, missing-detail, wrong-model, and repair cases through the API."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from src.app.main import app, get_retriever
from src.generation.guardrails import claim_violations


def evaluate(cases: list[dict], *, graph_source: str, with_llm: bool) -> dict:
    os.environ["GRAPH_SOURCE"] = graph_source
    get_retriever.cache_clear()
    client = TestClient(app)
    rows = []
    for case in cases:
        response = client.post("/api/assist", json={
            "question": case["question"], "model": case["model"],
            "symptom": case["symptom"], "observed_test": case.get("observed_test"),
            "mode": "hybrid", "limit": 8, "generate": with_llm,
        })
        response.raise_for_status()
        body = response.json()
        actual_policy = body["intake"]["status"]
        expected_doc = case.get("expected_doc_id")
        rank = next((i for i, hit in enumerate(body["sources"][:5], 1)
                     if hit["doc_id"] == expected_doc), None) if expected_doc else None
        rows.append({"question": case["question"], "model": case["model"],
                     "symptom": case["symptom"],
                     "expected_policy": case["expected_policy"],
                     "expected_answer_status": case.get("expected_answer_status"),
                     "actual_policy": actual_policy,
                     "expected_doc_id": expected_doc,
                     "manual_rank_at_5": rank,
                     "answer_status": body["answer_status"],
                     "answer": body["answer"] if with_llm else None})
    known = [row for row in rows if row["expected_doc_id"]]
    ready = [row for row in rows if row["actual_policy"] == "ready"]
    answer_labeled = [row for row in rows if row["expected_answer_status"]]
    delivered = [row for row in rows if row["answer_status"] == "generated" and row["answer"]]
    claim_flags = sum(bool(claim_violations(row["answer"], row["answer"]["sources"],
                                            row["question"], row["model"],
                                            row["symptom"]))
                      for row in delivered)
    return {"case_count": len(rows), "known_manual_count": len(known),
            "policy_accuracy": round(sum(row["expected_policy"] == row["actual_policy"]
                                         for row in rows) / len(rows), 3),
            "manual_recall_at_5": round(sum(row["manual_rank_at_5"] is not None
                                            for row in known) / len(known), 3),
            "intake_ready_count": len(ready) if with_llm else None,
            "validated_answer_count": sum(row["answer_status"] == "generated"
                                          for row in ready)
                                      if with_llm else None,
            "generation_not_delivered_count": sum(row["answer_status"] != "generated"
                                                  for row in ready)
                                            if with_llm else None,
            "delivered_claim_rule_flags": claim_flags if with_llm else None,
            "answer_status_accuracy": round(sum(row["answer_status"] == row["expected_answer_status"]
                                                for row in answer_labeled) / len(answer_labeled), 3)
                                      if with_llm and answer_labeled else None,
            "with_llm": with_llm, "cases": rows}


def write_report(report: dict, source: str, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"graph_source": source, **report}, indent=2) + "\n", encoding="utf-8")
    lines = ["# New-case repair assistant evaluation", "",
             f"Graph: **{source}** · Cases: **{report['case_count']}** · "
             f"Intake/request policy accuracy: **{report['policy_accuracy']:.3f}** · "
             f"Known-manual Recall@5: **{report['manual_recall_at_5']:.3f}**", ""]
    if report["with_llm"]:
        lines += [f"Intake-ready requests: **{report['intake_ready_count']}**. "
                  f"Validated Qwen answers: **{report['validated_answer_count']}/"
                  f"{report['intake_ready_count']}** intake-ready requests. "
                  f"Generation attempts without a delivered answer: "
                  f"**{report['generation_not_delivered_count']}**. "
                  f"Delivered answers flagged by automated claim rules: "
                  f"**{report['delivered_claim_rule_flags']}**.", "",
                  "These delivered-answer checks reuse the application rules and are "
                  "not an independent expert assessment of factual or mechanical safety.", ""]
    lines += ["| Model and question | Expected intake/request gate | Actual intake/request gate | Manual rank | Expected answer | Actual answer |",
              "|---|---|---|---:|---|---|"]
    for row in report["cases"]:
        label = (row["model"] + ": " + row["question"]).replace("|", "\\|")
        lines.append(f"| {label} | {row['expected_policy']} | {row['actual_policy']} | "
                     f"{row['manual_rank_at_5'] or '—'} | "
                     f"{row['expected_answer_status'] or '—'} | {row['answer_status']} |")
    lines += ["", "These cases were added after the original retrieval evaluation and "
              "include different manuals, missing details, and a wrong model. They are "
              "a small regression set, not a general accuracy estimate. "
              "A human must review generated guidance for mechanical correctness.", ""]
    output.with_suffix(".md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--graph-source", choices=("csv", "neo4j"), default="csv")
    parser.add_argument("--with-llm", action="store_true")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "data/reports/holdout_evaluation.json")
    args = parser.parse_args()
    cases = json.loads((ROOT / "data/evaluation/holdout_cases.json").read_text(encoding="utf-8"))
    report = evaluate(cases, graph_source=args.graph_source, with_llm=args.with_llm)
    write_report(report, args.graph_source, args.output)
    print(json.dumps({key: value for key, value in report.items() if key != "cases"}, indent=2))


if __name__ == "__main__":
    main()
