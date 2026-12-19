"""Reproducible evaluation of retrieval, API edge cases, and local LLM answers.

Writes a checkpoint after each case so slow or interrupted runs retain evidence.
No application behavior is changed by this evaluator.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import statistics
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from src.app.main import app, get_retriever
from src.generation.answer import AnswerGenerationError, generate_answer, validate_answer
from src.generation.guardrails import assess_intake, claim_violations
from src.retrieval.hybrid import HybridRetriever, Neo4jGraph
from src.retrieval.local_graph import LocalGraph

MODES = ("vector", "graph", "hybrid", "tiered_graph", "tiered_hybrid")


def save(report, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def retrieval(retriever, examples):
    cases = json.loads((ROOT / "data/evaluation/cases.json").read_text(encoding="utf-8"))
    cases += json.loads((ROOT / "data/evaluation/tiered_cases.json").read_text(encoding="utf-8"))
    cases += [{"query": " ".join((c["model"], c["symptom"], c["question"])),
               "expected_doc_id": c["expected_doc_id"], "type": c["type"]}
              for c in examples if c.get("expected_doc_id")]
    # Exclude initial embedding-model startup from the latency measurements.
    retriever._vector_hits(cases[0]["query"], 1)
    result = {}
    for mode in MODES:
        rows = []
        for case in cases:
            start = time.perf_counter()
            hits = retriever.search(case["query"], mode=mode, limit=5)
            rank = next((i for i, h in enumerate(hits, 1)
                         if h["doc_id"] == case["expected_doc_id"]), None)
            valid = all(h["graph_step_id"] in retriever.step_to_chunk and
                        int(retriever.metadata[retriever.step_to_chunk[h["graph_step_id"]]]["order"])
                        == h["order"] for h in hits)
            rows.append({**case, "rank": rank, "metadata_valid": valid,
                         "top_docs": [h["doc_id"] for h in hits],
                         "latency_ms": round((time.perf_counter() - start) * 1000, 2)})
        result[mode] = {"case_count": len(rows),
                        "recall_at_5": round(sum(r["rank"] is not None for r in rows) / len(rows), 4),
                        "mrr": round(sum(1 / r["rank"] for r in rows if r["rank"]) / len(rows), 4),
                        "top1_count": sum(r["rank"] == 1 for r in rows),
                        "median_ms": round(statistics.median(r["latency_ms"] for r in rows), 2),
                        "metadata_valid": all(r["metadata_valid"] for r in rows), "cases": rows}
        print(f"retrieval {mode}: {result[mode]['recall_at_5']}", flush=True)
    return result


def api_checks(client, examples):
    rows = []
    for case in examples:
        start = time.perf_counter()
        response = client.post("/api/assist", json={
            "model": case["model"], "symptom": case["symptom"],
            "question": case["question"], "generate": False, "mode": "hybrid"})
        body = response.json()
        intake = body.get("intake", {}).get("status")
        expected = case.get("expected_intake")
        rows.append({"id": case["id"], "type": case["type"],
                     "http_status": response.status_code, "intake": intake,
                     "expected_intake": expected,
                     "pass": intake == expected if expected else None,
                     "top_title": body.get("sources", [{}])[0].get("title") if body.get("sources") else None,
                     "latency_ms": round((time.perf_counter() - start) * 1000, 2)})
    base = {"question": "Where is the pump?", "model": "Keurig K75",
            "symptom": "pump not working", "generate": False}
    invalid = [("missing question", {"model": "Keurig K75"}, 422),
               ("short question", {**base, "question": "a"}, 422),
               ("long question", {**base, "question": "x" * 501}, 422),
               ("whitespace question", {**base, "question": "   "}, 422),
               ("invalid mode", {**base, "mode": "unknown"}, 422),
               ("zero limit", {**base, "limit": 0}, 422),
               ("large limit", {**base, "limit": 11}, 422),
               ("long model", {**base, "model": "x" * 121}, 422)]
    boundaries = [{"name": name, "expected": expected,
                   "actual": client.post("/api/assist", json=payload).status_code}
                  for name, payload, expected in invalid]
    for row in boundaries:
        row["pass"] = row["actual"] == row["expected"]
    routes = [{"path": path, "http_status": client.get(path).status_code}
              for path in ("/", "/app.js", "/app.css", "/docs", "/api/health")]
    return {"examples": rows, "boundaries": boundaries, "routes": routes}


def validator_probes():
    evidence = [{"id": "S1", "doc_id": "demo", "order": 0,
                 "title": "Panel inspection", "text": "Do not remove the panel. The motor is disconnected."}]
    base = {"diagnosis": "", "diagnosis_citations": [], "safety_notes": [], "uncertainty": ""}
    cases = [("negation inversion", "Remove the panel."),
             ("unsupported measurement unit", "Inspect the panel at 0 volts."),
             ("wrong component with shared verb", "Remove the heating element.")]
    rows = []
    for name, instruction in cases:
        payload = {**base, "repair_steps": [{"instruction": instruction, "citations": ["S1"]}]}
        try:
            answer = validate_answer(payload, evidence)
            issues = claim_violations(answer, evidence, "panel inspection", "", "panel inspection")
            rows.append({"name": name, "instruction": instruction, "rejected": bool(issues),
                         "violations": issues, "cited_text": evidence[0]["text"]})
        except AnswerGenerationError as exc:
            rows.append({"name": name, "rejected": True, "reason": str(exc)})
    rows.append({"name": "no retrieved evidence intake", "result":
                 assess_intake("Acme ZX999", "device will not start", None, None)})
    unit_source = [{"id": "S1", "doc_id": "demo", "order": 0,
                    "title": "Panel removal", "text": "Remove the 6 screws from the panel."}]
    payload = {**base, "repair_steps": [{"instruction": "Inspect the panel at 6 volts.",
                                        "citations": ["S1"]}]}
    issues = claim_violations(validate_answer(payload, unit_source), unit_source,
                              "panel inspection", "", "panel inspection")
    rows.append({"name": "number reused with invented unit", "rejected": bool(issues),
                 "violations": issues, "instruction": payload["repair_steps"][0]["instruction"],
                 "cited_text": unit_source[0]["text"]})
    return rows


def llm_checks(client, examples, report, output):
    report["llm"] = []
    for case in (c for c in examples if c.get("llm")):
        errors = []
        def traced(*args, **kwargs):
            try:
                return generate_answer(*args, **kwargs)
            except Exception as exc:
                errors.append({"type": type(exc).__name__, "message": str(exc)})
                raise
        start = time.perf_counter()
        with patch("src.app.main.generate_answer", side_effect=traced):
            response = client.post("/api/assist", json={
                "question": case["question"], "model": case["model"],
                "symptom": case["symptom"], "observed_test": case.get("observed_test"),
                "mode": "hybrid", "limit": 8, "generate": True})
        body = response.json()
        report["llm"].append({**case, "http_status": response.status_code,
                              "elapsed_seconds": round(time.perf_counter() - start, 2),
                              "status": body.get("answer_status"), "intake": body.get("intake"),
                              "errors": errors, "response": body})
        save(report, output)
        print(f"LLM {case['id']}: {body.get('answer_status')} ({report['llm'][-1]['elapsed_seconds']}s)", flush=True)
    report["llm_summary"] = dict(Counter(row["status"] for row in report["llm"]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--graph-source", choices=("csv", "neo4j"), default="csv")
    parser.add_argument("--phase", choices=("core", "llm", "all"), default="core")
    parser.add_argument("--output", type=Path, default=ROOT / "data/reports/comprehensive_csv.json")
    args = parser.parse_args()
    os.environ["GRAPH_SOURCE"] = args.graph_source
    examples = json.loads((ROOT / "data/evaluation/comprehensive_cases.json").read_text(encoding="utf-8"))
    get_retriever.cache_clear()
    client = TestClient(app, raise_server_exceptions=False)
    report = {"started_at_utc": datetime.now(timezone.utc).isoformat(),
              "graph_source": args.graph_source, "phase": args.phase,
              "status": "running", "example_count": len(examples)}
    save(report, args.output)
    if args.phase in ("core", "all"):
        retriever = get_retriever()
        report["retrieval"] = retrieval(retriever, examples)
        report["api"] = api_checks(client, examples)
        report["validator_probes"] = validator_probes()
        save(report, args.output)
    if args.phase in ("llm", "all"):
        llm_checks(client, examples, report, args.output)
    report["status"] = "complete"
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    save(report, args.output)
    print(f"report: {args.output}", flush=True)


if __name__ == "__main__":
    main()
