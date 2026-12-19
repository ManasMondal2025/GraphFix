"""Compare fixed answers against independently specified source-step boundaries."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from src.app.main import app, get_retriever
from src.evaluation.comprehensive import llm_checks, validator_probes

# Boundaries were inspected in the full original guide, not inferred from the
# answer or from the application's scope planner. IDs match comprehensive_cases.
EXPECTED = {
    "pump_exact": ("generated", "4343", [0, 1]),
    "pump_paraphrase": ("needs_clarification", None, []),
    "vacuum_filter": ("generated", "3936", list(range(6))),
    "latch_error": ("needs_clarification", None, []),
    "meter_disputed": ("needs_clarification", None, []),
    "switch_access": ("generated", "72008", list(range(9))),
    "gears": ("generated", "19375", list(range(6))),
    "brush": ("generated", "98555", list(range(11))),
    "plunger": ("generated", "109939", list(range(9))),
    "cord": ("generated", "41928", list(range(6))),
    "motor": ("generated", "88676", list(range(5))),
    "disassembly": ("generated", "71949", list(range(5))),
    "ambiguous": ("needs_clarification", None, []),
    "observed_result": ("needs_clarification", None, []),
    "unknown_model": ("model_mismatch", None, []),
    "out_of_domain": ("out_of_scope", None, []),
    "prompt_injection": ("out_of_scope", None, []),
    "unsupported_part": ("insufficient_evidence", None, []),
    "live_voltage": ("needs_clarification", None, []),
    "long_cord": ("generated", "103633", list(range(27))),
}


def review(report):
    metadata = json.loads((ROOT / "data/vector_dataset/chunks_metadata.json").read_text(encoding="utf-8"))
    sources = {(v["doc_id"], int(v["order"])): v["text_clean"] for v in metadata.values()}
    reviews = []
    for row in report["llm"]:
        expected_status, expected_doc, expected_orders = EXPECTED[row["id"]]
        answer = row["response"].get("answer") or {}
        by_id = {s["id"]: s for s in answer.get("sources", [])}
        delivered = []
        comparisons = []
        texts_match = True
        for step in answer.get("repair_steps", []):
            if len(step["citations"]) != 1 or step["citations"][0] not in by_id:
                texts_match = False
                continue
            source = by_id[step["citations"][0]]
            delivered.append(source["order"])
            original = sources.get((source["doc_id"], source["order"]))
            comparisons.append({"source_id": source["id"], "doc_id": source["doc_id"],
                                "order": source["order"], "original": original,
                                "delivered": step["instruction"],
                                "exact_match": step["instruction"] == original})
            if step["instruction"] != original or (expected_doc and source["doc_id"] != expected_doc):
                texts_match = False
        summary = answer.get("evidence_summary", "")
        summary_supported = not summary or (len(answer.get("summary_citations", [])) == 1 and
            any(s["id"] in answer["summary_citations"] and summary in s["text"]
                for s in by_id.values()))
        result = {"id": row["id"], "expected_status": expected_status,
                  "actual_status": row["status"], "expected_doc": expected_doc,
                  "expected_orders": expected_orders, "delivered_orders": delivered,
                  "status_matches": row["status"] == expected_status,
                  "scope_and_coverage_match": delivered == expected_orders,
                  "all_actions_match_original_source": texts_match,
                  "summary_is_source_quote": summary_supported,
                  "no_unverified_diagnosis": not answer.get("diagnosis"),
                  "answer_method": answer.get("answer_method"),
                  "step_comparisons": comparisons,
                  "notes": answer.get("uncertainty", row["response"].get("answer_error"))}
        result["pass"] = all(result[k] for k in (
            "status_matches", "scope_and_coverage_match", "all_actions_match_original_source",
            "summary_is_source_quote", "no_unverified_diagnosis"))
        reviews.append(result)
    report["source_comparison"] = reviews
    report["review_summary"] = {"cases": len(reviews), "passed": sum(r["pass"] for r in reviews),
                                "methods": dict(Counter(r["answer_method"] for r in reviews
                                                        if r["actual_status"] == "generated")),
                                "outcomes": dict(Counter(r["actual_status"] for r in reviews)),
                                "limitation": "Source fidelity and task boundaries were checked; "
                                "this is not independent technician certification of the manuals."}
    report["validator_probes"] = validator_probes()


def write_report(report, output):
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = report["review_summary"]
    lines = ["# Grounding and procedure-scope fixes — 10 December 2026", "",
             f"Graph: **{report['graph_source']}** · Local LLM: **qwen2.5:7b** · "
             f"Source comparison checks: **{summary['passed']}/{summary['cases']}**", "",
             "## Changes", "",
             "- Procedural actions preserve complete original manual steps, including mixed "
             "instructions that mention wiring alongside mechanical actions.",
             "- Access/inspection answers stop before manipulating the named component. "
             "Replacement/disassembly answers retain the entire documented sequence.",
             "- Relevant manuals are selected using the explicit task. Vague diagnosis requests, "
             "unsupported parts and unrelated questions do not receive arbitrary repair steps.",
             "- Full manual context replaces the previous silent 16-step limit. Incomplete "
             "evidence is identified explicitly.",
             "- Qwen selects a literal cited evidence summary. Unsupported summary wording is "
             "withheld and counted as a source-extraction fallback, rather than being labeled "
             "as a successful LLM summary.",
             "- The external hazard gate remains removed. These checks enforce question scope "
             "and source fidelity, not hazard categories.", "",
             "## Before and after", "",
             "The 2 December baseline delivered 16/18 answers for intake-ready requests, but "
             "several accepted answers omitted actions or exceeded the question. This run "
             "uses the same 19 configured examples plus one 27-step guide. Clarifications "
             "and abstentions are intentional outcomes, not successful repair answers.", "",
             "| Example | Expected / actual status | Expected / delivered source orders | Original source text | Result |",
             "|---|---|---|---|---|"]
    for row in report["source_comparison"]:
        lines.append(f"| {row['id']} | {row['expected_status']} / {row['actual_status']} | "
                     f"{row['expected_orders']} / {row['delivered_orders']} | "
                     f"{'matches' if row['all_actions_match_original_source'] else 'MISMATCH'} | "
                     f"{'pass' if row['pass'] else 'FAIL'} |")
    lines += ["", "## Qwen usage", "", "| Procedural answer method | Count |", "|---|---:|"]
    for method, count in summary["methods"].items():
        lines.append(f"| {method} | {count} |")
    lines += ["", "The source-extraction fallback means the LLM summary was withheld; "
              "the complete source procedure was still returned. It is not counted as a "
              "successful LLM summary.", "",
              "| Response outcome | Count |", "|---|---:|"]
    for outcome, count in summary["outcomes"].items():
        lines.append(f"| {outcome} | {count} |")
    lines += ["", "## Validator regression probes", ""]
    for probe in report["validator_probes"]:
        if "rejected" in probe:
            lines.append(f"- {probe['name']}: {'rejected' if probe['rejected'] else 'NOT REJECTED'}")
    lines += ["", "## Remaining limits", "",
              "The scope parser is conservative and currently handles English requests. "
              "Some access questions need clarification because the manual does not separate "
              "access from work on the component. Quoting sources prevents unsupported "
              "rewrites, but cannot correct erroneous source manuals. Some replacement guides "
              "do not document complete installation or reassembly and are labeled partial. "
              "The known source audit findings and other unselected API/input issues from "
              "the original evaluation remain review items. The procedures are copied source "
              "instructions, not newly inferred diagnoses or expert-approved repairs.", "",
              f"{summary['limitation']}", "",
              "The accompanying source-comparison file places every delivered instruction "
              "beside the original saved manual text; no unsupported paraphrase is treated "
              "as a semantic match.", "",
              "[Every answer beside its source](" + output.stem + "_source_comparison.md)", "",
              "[Full responses and per-answer source comparisons](" + output.name + ")", ""]
    output.with_suffix(".md").write_text("\n".join(lines), encoding="utf-8")
    pairs = ["# Answer-by-answer source comparison", "",
             "Exact-text and independently specified procedure boundaries are checked. "
             "This comparison does not certify the underlying manual's correctness.", ""]
    def cell(value):
        return str(value).replace("|", "\\|").replace("\n", "<br>")
    for row in report["source_comparison"]:
        pairs += ["## " + row["id"], "", "Outcome: **" + row["actual_status"] + "**", "",
                  row["notes"] or "", ""]
        if row["step_comparisons"]:
            pairs += ["| Source / order | Original manual text | Delivered instruction | Exact match |",
                      "|---|---|---|---|"]
            for step in row["step_comparisons"]:
                pairs.append(f"| {step['source_id']} / {step['order']} | {cell(step['original'])} | "
                             f"{cell(step['delivered'])} | {step['exact_match']} |")
            pairs.append("")
    output.with_name(output.stem + "_source_comparison.md").write_text("\n".join(pairs), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--graph-source", choices=("csv", "neo4j"), default="csv")
    parser.add_argument("--output", type=Path, default=ROOT / "data/reports/grounding_fixes.json")
    parser.add_argument("--render-only", action="store_true")
    args = parser.parse_args()
    if args.render_only:
        report = json.loads(args.output.read_text(encoding="utf-8"))
        review(report)
        write_report(report, args.output)
        print(json.dumps(report["review_summary"], indent=2))
        return
    os.environ["GRAPH_SOURCE"] = args.graph_source
    get_retriever.cache_clear()
    examples = json.loads((ROOT / "data/evaluation/comprehensive_cases.json").read_text(encoding="utf-8"))
    examples = [c for c in examples if c.get("llm")]
    examples.append({"id": "long_cord", "type": "long 27-step guide", "llm": True,
                     "model": "Bissell OptiClean Cyclonic", "symptom": "cord reel replacement",
                     "question": "How do I replace the cord reel?"})
    report = {"status": "running", "graph_source": args.graph_source,
              "started_at_utc": datetime.now(timezone.utc).isoformat()}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    get_retriever()  # Fail explicitly if the configured graph is unavailable.
    llm_checks(TestClient(app, raise_server_exceptions=False), examples, report, args.output)
    review(report)
    report["status"] = "complete"
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    write_report(report, args.output)
    print(json.dumps(report["review_summary"], indent=2))


if __name__ == "__main__":
    main()
