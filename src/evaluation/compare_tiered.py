"""Paired retrieval comparison of flat and tiered graph search."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.retrieval.hybrid import HybridRetriever, Neo4jGraph
from src.retrieval.local_graph import LocalGraph


MODES = ("graph", "tiered_graph", "hybrid", "tiered_hybrid")


def compare(retriever, cases: list[dict], limit: int = 5) -> dict:
    # Load the embedding model before timing so first-use startup is excluded.
    retriever._vector_hits(cases[0]["query"], 1)
    results = {mode: [] for mode in MODES}
    for case in cases:
        for mode in MODES:
            start = time.perf_counter()
            hits = retriever.search(case["query"], mode=mode, limit=limit)
            elapsed_ms = (time.perf_counter() - start) * 1000
            rank = next((i for i, hit in enumerate(hits, 1)
                         if hit["doc_id"] == case["expected_doc_id"]), None)
            results[mode].append({"query": case["query"],
                                  "expected_doc_id": case["expected_doc_id"],
                                  "first_relevant_rank": rank,
                                  "top_doc_ids": [hit["doc_id"] for hit in hits],
                                  "latency_ms": round(elapsed_ms, 1)})
    summaries = {}
    for mode, rows in results.items():
        summaries[mode] = {
            "recall_at_k": round(sum(row["first_relevant_rank"] is not None
                                      for row in rows) / len(rows), 3),
            "mrr": round(sum(1 / row["first_relevant_rank"]
                             for row in rows if row["first_relevant_rank"]) / len(rows), 3),
            "top1_manual_accuracy": round(sum(row["first_relevant_rank"] == 1
                                              for row in rows) / len(rows), 3),
            "median_latency_ms": round(statistics.median(row["latency_ms"] for row in rows), 1),
            "cases": rows,
        }
    changes = {}
    for flat, tiered in (("graph", "tiered_graph"), ("hybrid", "tiered_hybrid")):
        changes[tiered] = {
            "gains": [cases[i]["query"] for i in range(len(cases))
                      if results[flat][i]["first_relevant_rank"] is None
                      and results[tiered][i]["first_relevant_rank"] is not None],
            "regressions": [cases[i]["query"] for i in range(len(cases))
                            if results[flat][i]["first_relevant_rank"] is not None
                            and results[tiered][i]["first_relevant_rank"] is None],
        }
    return {"case_count": len(cases), "k": limit, "modes": summaries, "changes": changes}


def write_report(report: dict, source: str, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"graph_source": source, **report}, indent=2) + "\n", encoding="utf-8")
    lines = ["# Tiered graph retrieval comparison", "",
             f"Graph source: **{source}** · Queries: **{report['case_count']}** "
             f"· k: **{report['k']}**", "",
             "| Mode | Recall@5 | MRR | Top-1 manual | Median latency (ms) |",
             "|---|---:|---:|---:|---:|"]
    for mode, summary in report["modes"].items():
        lines.append(f"| {mode} | {summary['recall_at_k']:.3f} | "
                     f"{summary['mrr']:.3f} | {summary['top1_manual_accuracy']:.3f} "
                     f"| {summary['median_latency_ms']:.1f} |")
    lines += ["", "## Paired changes", ""]
    for mode, change in report["changes"].items():
        lines += [f"### {mode}", "",
                  f"Gains: **{len(change['gains'])}** · "
                  f"Regressions: **{len(change['regressions'])}**", ""]
        for key in ("gains", "regressions"):
            for query in change[key]:
                lines.append(f"- {key[:-1].title()}: {query}")
        if not change["gains"] and not change["regressions"]:
            lines.append("- No top-5 changes.")
        lines.append("")
    lines += ["The eight original cases plus twenty additional queries labeled "
              "from distinct manual titles form a small known-manual smoke set. "
              "Results do not establish general accuracy, and latency reflects "
              "one local run after model startup.", ""]
    output.with_suffix(".md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--graph-source", choices=("csv", "neo4j"), default="csv")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "data/reports/tiered_comparison.json")
    args = parser.parse_args()
    cases = json.loads((ROOT / "data/evaluation/cases.json").read_text(encoding="utf-8"))
    cases += json.loads((ROOT / "data/evaluation/tiered_cases.json").read_text(encoding="utf-8"))
    graph = Neo4jGraph.from_environment() if args.graph_source == "neo4j" else LocalGraph()
    try:
        report = compare(HybridRetriever(graph=graph), cases)
        write_report(report, args.graph_source, args.output)
        print(json.dumps({mode: {key: value for key, value in summary.items()
                                 if key != "cases"}
                          for mode, summary in report["modes"].items()}, indent=2))
    finally:
        graph.close()


if __name__ == "__main__":
    main()
