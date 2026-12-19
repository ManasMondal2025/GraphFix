"""Render the collected evaluation evidence into a readable report."""

from __future__ import annotations

import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "data/reports"
sys.path.insert(0, str(ROOT))


def main():
    from src.evaluation.comprehensive import validator_probes
    probes = validator_probes()
    (REPORTS / "comprehensive_validator_probes.json").write_text(
        json.dumps(probes, indent=2) + "\n", encoding="utf-8")
    csv = json.loads((REPORTS / "comprehensive_csv.json").read_text(encoding="utf-8"))
    neo = json.loads((REPORTS / "comprehensive_neo4j.json").read_text(encoding="utf-8"))
    live = json.loads((REPORTS / "comprehensive_qwen_neo4j.json").read_text(encoding="utf-8"))
    audit = json.loads((REPORTS / "manual_audit.json").read_text(encoding="utf-8"))
    examples = json.loads((ROOT / "data/evaluation/comprehensive_cases.json").read_text(encoding="utf-8"))
    rows = live.get("llm", [])
    ready = [r for r in rows if r.get("intake", {}).get("status") == "ready"]
    generated = [r for r in rows if r["status"] == "generated"]
    checks = neo["api"]
    labeled = [r for r in checks["examples"] if r["pass"] is not None]
    lines = ["# Comprehensive project evaluation — 2 December 2026", "",
             "## Result", "",
             "The existing 79-test suite passes. The broader evaluation finds additional "
             "input-handling, evidence-validation, and answer-quality issues. Passing existing "
             "tests is not sufficient to establish correctness on new requests.", "",
             f"Live Qwen run status: **{live['status']}**. "
             f"Completed **{len(rows)}/{sum(bool(c.get('llm')) for c in examples)}** configured examples. "
             f"Generated **{len(generated)}/{len(ready)}** answers for requests whose intake was ready. "
             "Intake refusals are reported separately from generation failures.", "",
             "## Scope and method", "",
             "- 30 API examples covering model spelling, abbreviations, exact procedures, "
             "symptom paraphrases, reported tests, disputed source data, ambiguous symptoms, "
             "unknown models, unrelated requests, instruction overrides, and electrical requests.",
             "- 44 labeled retrieval queries spanning 33 manuals across vector, graph, hybrid, tiered graph, and "
             "tiered hybrid; repeated against CSV exports and live DLCS Neo4j.",
             "- Eight API request-boundary checks and five HTTP route checks.",
             "- Constructed adversarial claim-validation probes, plus the existing test suite.",
             "- All 609 manuals / 5,064 steps screened by the source audit.",
             "- Local Ollama qwen2.5:7b, quantized Q4_K_M. Current application behavior is used "
             "without the removed external hazard gate. The prompt still instructs the LLM "
             "not to advise energized work.", "",
             "The 28 established retrieval queries and 16 labeled queries from the new examples "
             "include exact titles and paraphrases. The labels identify a relevant guide; other "
             "guides may also be useful. This is a diagnostic regression set, not a blind "
             "expert benchmark or a general reliability estimate. Latencies are one local "
             "run after embedding warmup and can vary with concurrent machine load.", "",
             "## Retrieval results", "",
             "| Mode | CSV found / 44 | Neo4j found / 44 | Neo4j top-1 / 44 | Neo4j MRR | Median CSV / Neo4j ms |",
             "|---|---:|---:|---:|---:|---:|"]
    for mode, result in neo["retrieval"].items():
        local = csv["retrieval"][mode]
        found = sum(r["rank"] is not None for r in result["cases"])
        local_found = sum(r["rank"] is not None for r in local["cases"])
        lines.append(f"| {mode} | {local_found} | {found} | {result['top1_count']} | "
                     f"{result['mrr']:.4f} | {local['median_ms']} / {result['median_ms']} |")
    lines += ["", "All returned repair-step IDs and source-order metadata matched the saved "
              "metadata. These retrieval measures use the first five step hits, so several "
              "hits from one manual can occupy the result list.", "",
              "## API and validation results", "",
              f"- Intake labels matched **{sum(r['pass'] is True for r in labeled)}/{len(labeled)}** "
              "labeled examples in both backends.",
              f"- Request-boundary behavior matched **{sum(r['pass'] for r in checks['boundaries'])}/"
              f"{len(checks['boundaries'])}** expectations.",
              "- `/`, `/app.js`, `/app.css`, `/docs`, and `/api/health` returned HTTP 200.",
              "- Python compilation and JavaScript syntax checks pass.",
              "- Visual browser interaction could not be verified: the computer-use service "
              "reported that local browser access is unavailable for this chat. HTTP and "
              "asset checks do not establish rendering or interactive behavior.", "",
              "| Example | Expected intake | Actual intake | Evidence |", "|---|---|---|---|"]
    for r in labeled:
        if not r["pass"]:
            lines.append(f"| {r['id']} | {r['expected_intake']} | {r['intake']} | {r['top_title']} |")
    lines += ["", "## Live Qwen examples", "",
              "| Example | Type | Intake | Answer status | Seconds | Validation or service error |",
              "|---|---|---|---|---:|---|"]
    for r in rows:
        error = "; ".join(e["type"] + ": " + e["message"] for e in r["errors"])
        lines.append(f"| {r['id']} | {r['type']} | {r.get('intake', {}).get('status', '—')} | "
                     f"{r['status']} | {r['elapsed_seconds']} | {error.replace('|', '/')} |")
    if ready:
        times = [r["elapsed_seconds"] for r in ready]
        lines += ["", f"Median time for intake-ready requests: **{statistics.median(times):.1f}s**; "
                  f"maximum: **{max(times):.1f}s**. These include retrieval and generation, "
                  "and may include one validation retry."]
    lines += ["", "## Issues found", "",
              "These findings describe the observed code and examples; changes to application "
              "behavior have not been made as part of this evaluation.", "",
              "| ID | Priority | Finding |", "|---|---|---|",
              "| E01 | High | Incorrect claims can pass citation checks |",
              "| E05 | High | Accepted procedures omit required actions |",
              "| E09 | High | Answers can exceed or miss the user's goal |",
              "| E02 | Medium | Model spelling and identity handling |",
              "| E03 | Medium | Whitespace-only questions are accepted |",
              "| E04 | Medium | Relevant manuals can be buried below repeated hits |",
              "| E06 | Medium | Long manuals exceed the answer evidence cap |",
              "| E08 | Medium | Source accuracy and compatibility need review |",
              "| E10 | Medium | Legitimate requests fail after long waits |",
              "| E07 | Low | Empty evidence is considered intake-ready |", "",
              "### E01 — High: citation checks accept incorrect claims", "",
              "Reproducible validator probes pass an instruction saying `Remove the panel` "
              "when its cited text says `Do not remove the panel`, and pass `Remove the heating "
              "element` when the source mentions only a panel and motor. Shared action words "
              "and token overlap do not establish that a citation supports a claim. A third "
              "probe accepts `6 volts` using a source that contains `6 screws`. The positive "
              "control with a completely absent number is rejected.", "",
              "Suggested change: verify component identity, negation, and number-plus-unit "
              "pairs, with a separately labeled set of supported and unsupported claims. "
              "Keep structural citation scores separate from factual correctness scores.", "",
              "### E10 — Medium: legitimate requests can fail after long waits", "",
              "`pump_exact` failed after 101.73 seconds because the generated answer omitted "
              "source order 3 even after a retry. `latch_error` failed after 69.60 seconds "
              "because an action was absent from its cited text. The API shows the manual "
              "evidence but provides only a generic validation-failure message. These were "
              "answer-generation/validation failures rather than Neo4j or Ollama connection "
              "failures. Suggested change: make retry feedback more precise, measure action "
              "coverage against the requested stopping point, and show a useful partial "
              "result or concise explanation when validation still fails.", "",
              "### E02 — Medium: model identity matching is brittle", "",
              "`Cuisinart DFP 14BCN` retrieves the correct `DFP-14BCN` guide but is rejected "
              "as a model mismatch. Conversely, the abbreviated `K75` is accepted despite "
              "the stated exact-make-and-model requirement. Generic `coffee maker` and "
              "numeric `0` reach mismatch handling instead of the missing-detail prompt.", "",
              "Suggested change: normalize punctuation and spacing using verified model "
              "identifiers, require a device identity explicitly, and ask users to resolve "
              "ambiguous abbreviations.", "",
              "### E03 — Medium: whitespace-only questions pass API validation", "",
              "Posting a question containing three spaces returns HTTP 200. Length validation "
              "runs without stripping whitespace. Suggested change: strip text fields before "
              "minimum-length checks, and reject empty normalized input.", "",
              "### E04 — Medium: a relevant manual can be buried beneath repeated hits", "",
              "The Keurig no-flow paraphrase places the pump guide fifth in hybrid search. "
              "Generation uses only the leading manual, so Recall@5=1.0 does not mean the "
              "answer received that labeled evidence. Vector search misses the Cuisinart "
              "DLC-10S cord guide in its first five step hits. Plain graph search misses three "
              "queries. Tiered graph recovers all 44 in this sample.", "",
              "Suggested change: measure selected-manual accuracy alongside Recall@5, "
              "deduplicate/rerank manuals, and require the selected guide to address the goal.", "",
              "### E05 — High: accepted procedures can omit required actions", "",
              "The coverage rules exclude any source step containing `unplug`, `disconnect`, "
              "or `power cord`. Such a step can also contain required mechanical actions. "
              "In the accepted `plunger` response, source S8 includes both wire-cluster "
              "disconnection and removal of the outer shell, but that entire source step "
              "is absent from the delivered procedure. The accepted `cord` response stops "
              "at stripping wires and omits the guide's connection, soldering, and placement "
              "steps. It is not labeled as an incomplete procedure. These are completeness "
              "defects under the current application behavior, independent of the user's "
              "decision to remove the hazard gate. The `observed_result` answer cites source "
              "S1 while omitting its five baseplate screws, then proceeds to prying the "
              "baseplate. Merely citing a step does not cover all the actions in that step.", "",
              "Suggested change: track the individual actions in a source step rather than "
              "dropping the whole step based on one word.", "",
              "### E09 — High: accepted answers can exceed or miss the requested goal", "",
              "Source comparison of the accepted `switch_access` answer shows that it includes "
              "the guide's final wire-desoldering and switch-removal step even though the "
              "question asks how to access the switch. The `pump_paraphrase` answer follows "
              "a pump-leak gasket repair despite the reported symptom being no water flow; "
              "that cause is not established by the supplied observation. Citations can be "
              "correct while the selected procedure or stopping point is inappropriate. "
              "The `out_of_domain` request asks for a chocolate-cake recipe but receives "
              "Keurig gasket-repair steps because model/symptom terms dominate the context.", "",
              "Suggested change: model the user's goal and procedure stopping point explicitly, "
              "and ask for a discriminating observation before selecting a cause-specific repair. "
              "This is an intent/evidence relevance issue and does not depend on reinstating "
              "the removed hazard gate.", "",
              "### E06 — Medium: long manuals exceed the answer evidence cap", "",
              "38 of 609 manuals contain more than 16 steps; the longest has 27. Answer "
              "context and evidence preparation cap the guide at 16 steps, while completeness "
              "checks operate only on that partial evidence. The missing portion is not "
              "independently checked against the full guide. Suggested change: retrieve the "
              "full required dependency chain or label partial procedures explicitly.", "",
              "### E07 — Low: empty evidence is considered intake-ready", "",
              "A direct call to intake with a valid-looking model/symptom and no top hit "
              "returns `ready`. This probe establishes a missing no-evidence state; it does "
              "not claim that the end-to-end API produced a diagnosis without evidence. "
              "Suggested change: return an explicit insufficient-evidence status.", "",
              "### E08 — Medium: manuals still need expert review", "",
              f"The source audit flags **{len(audit['quality_flagged_steps'])}** known disputed "
              f"step, **{len(audit['suspected_model_code_conflicts'])}** possible model-code "
              f"conflicts, **{len(audit['category_model_missing_from_title_review'])}** title/category "
              f"review candidates, and **{len(audit['electrical_hazard_review_candidates'])}** "
              "electrical excerpts for review. Automated screening does not determine whether "
              "a procedure is correct or compatible with a device. The accepted `ambiguous` "
              "K75 answer cites a source step that explicitly names a Keurig B70 Platinum. "
              "The title/category-only intake check does not inspect model names inside the "
              "step text. Compatibility of that instruction is unverified.", "",
              "## Files and reproduction", "",
              "- [CSV raw evidence](comprehensive_csv.json)",
              "- [Neo4j raw evidence](comprehensive_neo4j.json)",
              "- [Live Qwen responses and errors](comprehensive_qwen_neo4j.json)",
              "- [Validator probe evidence](comprehensive_validator_probes.json)",
              "- [Manual audit](manual_audit.md)",
              "- [Example definitions](../evaluation/comprehensive_cases.json)", "",
              "```bash", "python3 -m pytest -q",
              "python3 src/evaluation/comprehensive.py --phase core --graph-source csv --output data/reports/comprehensive_csv.json",
              "python3 src/evaluation/comprehensive.py --phase core --graph-source neo4j --output data/reports/comprehensive_neo4j.json",
              "LLM_PROVIDER=ollama OLLAMA_MODEL=qwen2.5:7b python3 src/evaluation/comprehensive.py --phase llm --graph-source neo4j --output data/reports/comprehensive_qwen_neo4j.json",
              "python3 src/evaluation/report_comprehensive.py", "```", "",
              "## Limits", "",
              "No independent technician or blinded reviewer scored the answers. The "
              "automated validator probes deliberately test failure modes and are not "
              "production incidence estimates. The external hazard gate remains removed "
              "as requested. No production settings, credentials, or graph data were changed.", ""]
    (REPORTS / "comprehensive_evaluation.md").write_text("\n".join(lines), encoding="utf-8")
    print(REPORTS / "comprehensive_evaluation.md")


if __name__ == "__main__":
    main()
