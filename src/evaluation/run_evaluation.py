"""Compare vector, graph, and hybrid evidence on labeled repair queries."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.generation.answer import AnswerGenerationError, generate_answer
from src.generation.provider import ProviderError, provider_config
from src.retrieval.hybrid import HybridRetriever, Neo4jGraph
from src.retrieval.local_graph import LocalGraph


def evaluate(retriever, cases: list[dict], *, limit: int = 5,
             with_llm: bool = False, answer_modes: tuple[str, ...] = ("hybrid",),
             answer_limit: int = 8) -> dict:
    graph_orders = {item["entity_id"]: (str(item["doc_id"]), int(item["order"]))
                    for item in json.loads((ROOT / "data/graph_dataset/entities.json").read_text(encoding="utf-8"))
                    if item["entity_type"] == "REPAIR_STEP"}
    results = {}
    for mode in ("vector", "graph", "hybrid", "tiered_graph", "tiered_hybrid"):
        rows = []
        for case in cases:
            hits = retriever.search(case["query"], mode=mode, limit=limit)
            expected = case["expected_doc_id"]
            first_rank = next((i for i, hit in enumerate(hits, 1)
                               if hit["doc_id"] == expected), None)
            order_ok = all(graph_orders.get(hit["graph_step_id"]) ==
                           (hit["doc_id"], hit["order"]) for hit in hits)
            row = {"query": case["query"], "expected_doc_id": expected,
                   "first_relevant_rank": first_rank, "recall_at_k": first_rank is not None,
                   "step_order_metadata_valid": order_ok,
                   "top_doc_ids": [hit["doc_id"] for hit in hits]}
            if with_llm and mode in answer_modes:
                try:
                    answer_hits = retriever.search(case["query"], mode=mode, limit=answer_limit)
                    answer_hits = retriever.answer_context(
                        answer_hits, expand_manual=mode.startswith("tiered_"))
                    answer = generate_answer(case["query"], answer_hits)
                    row["answer_quality"] = {
                        "status": "validated" if answer.get('status') == 'generated' else answer.get('status', 'not_generated'),
                        "cited_steps": len(answer["repair_steps"]),
                        "diagnosis_cited": bool(answer["diagnosis_citations"]),
                        "uncertainty_reported": bool(answer["uncertainty"].strip()),
                        "safety_notes": len(answer["safety_notes"]),
                        "citation_and_order_checks_passed": answer.get('status') == 'generated',
                        "validation_warnings": answer.get("validation_warnings", []),
                        "human_review_status": "pending",
                    }
                    row["answer"] = answer
                except (ProviderError, httpx.HTTPError) as exc:
                    row["answer_quality"] = {"status": "service_error",
                                             "reason": type(exc).__name__}
                except AnswerGenerationError as exc:
                    row["answer_quality"] = {"status": "failed", "reason": str(exc)}
            rows.append(row)
        results[mode] = {
            "recall_at_k": round(sum(row["recall_at_k"] for row in rows) / len(rows), 3),
            "mean_reciprocal_rank": round(sum(1 / row["first_relevant_rank"]
                                              for row in rows if row["first_relevant_rank"]) / len(rows), 3),
            "step_order_metadata_valid": all(row["step_order_metadata_valid"] for row in rows),
            "cases": rows,
        }
    return {"case_count": len(cases), "k": limit,
            "answer_context_k": answer_limit if with_llm else None,
            "answer_modes": list(answer_modes) if with_llm else [],
            "answer_quality_status": "run" if with_llm else "not_run_no_llm_key",
            "modes": results}


def write_report(report: dict, graph_source: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"graph_source": graph_source, **report}, indent=2) + "\n", encoding="utf-8")
    lines = ["# GraphRAG evaluation", "",
             f"Graph source: **{graph_source}** · Queries: **{report['case_count']}** · k: **{report['k']}**", "",
             "| Mode | Recall@k | MRR | Step metadata valid |",
             "|---|---:|---:|---|" ]
    for mode, result in report["modes"].items():
        lines.append(f"| {mode} | {result['recall_at_k']:.3f} | "
                     f"{result['mean_reciprocal_rank']:.3f} | "
                     f"{'yes' if result['step_order_metadata_valid'] else 'no'} |")
    lines += ["", "## Query outcomes", "",
              "| Query | Expected manual | Vector | Graph | Hybrid | Tiered graph | Tiered hybrid |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for i in range(report["case_count"]):
        rows = {mode: data["cases"][i] for mode, data in report["modes"].items()}
        query = rows["vector"]["query"].replace("|", "\\|")
        ranks = [str(rows[mode]["first_relevant_rank"] or "—")
                 for mode in ("vector", "graph", "hybrid", "tiered_graph", "tiered_hybrid")]
        lines.append(f"| {query} | {rows['vector']['expected_doc_id']} | " + " | ".join(ranks) + " |")
    lines += ["", f"Answer quality: **{report['answer_quality_status']}** "
              f"({', '.join(report['answer_modes']) if report['answer_modes'] else 'no modes'}; "
              f"answer context k={report['answer_context_k']}).", "",
              "Automated answer checks require valid citations, one manual per repair step, "
              "and source step order, with a cited unplug instruction moved before access. "
              "Human review is still required to judge diagnostic "
              "correctness, omitted safety steps, and practical usefulness.", ""]
    if report["answer_modes"]:
        lines += ["| Query | Answer mode | Structure | Cited steps | Validation notes |",
                  "|---|---|---|---:|---|"]
        for mode in report["answer_modes"]:
            for row in report["modes"][mode]["cases"]:
                quality = row.get("answer_quality", {})
                notes = "; ".join(quality.get("validation_warnings", [])) or quality.get("reason", "") or "—"
                lines.append(f"| {row['query'].replace('|', chr(92) + '|')} | {mode} | "
                             f"{quality.get('status', 'not run')} | {quality.get('cited_steps', 0)} | "
                             f"{notes.replace('|', chr(92) + '|')} |")
        lines.append("")
    lines += [
              "The labeled queries cover five known manuals; these scores are a smoke "
              "comparison, not a general accuracy estimate.", ""]
    path.with_suffix(".md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--graph-source", choices=("csv", "neo4j"), default="csv")
    parser.add_argument("--with-llm", action="store_true")
    parser.add_argument("--answer-modes", default="hybrid",
                        help="Comma-separated modes for answer generation (default: hybrid)")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--answer-limit", type=int, default=8)
    parser.add_argument("--output", type=Path, default=ROOT / "data/reports/evaluation_summary.json")
    args = parser.parse_args()
    if args.with_llm and not provider_config()["configured"]:
        parser.error("--with-llm requires GEMINI_API_KEY, GROQ_API_KEY, or LLM_PROVIDER=ollama")
    answer_modes = tuple(mode.strip() for mode in args.answer_modes.split(",") if mode.strip())
    if any(mode not in {"vector", "graph", "hybrid", "tiered_graph", "tiered_hybrid"}
           for mode in answer_modes):
        parser.error("--answer-modes must contain vector, graph, hybrid, tiered_graph, or tiered_hybrid")
    graph = Neo4jGraph.from_environment() if args.graph_source == "neo4j" else LocalGraph()
    try:
        retriever = HybridRetriever(graph=graph)
        cases = json.loads((ROOT / "data/evaluation/cases.json").read_text(encoding="utf-8"))
        report = evaluate(retriever, cases, limit=args.limit, with_llm=args.with_llm,
                          answer_modes=answer_modes, answer_limit=args.answer_limit)
        write_report(report, args.graph_source, args.output)
        print(json.dumps({"graph_source": args.graph_source,
                          "answer_quality_status": report["answer_quality_status"],
                          "scores": {mode: {key: value for key, value in data.items()
                                            if key != "cases"}
                                     for mode, data in report["modes"].items()}}, indent=2))
    finally:
        graph.close()


if __name__ == "__main__":
    main()
