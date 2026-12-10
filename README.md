# Home Appliance Repair Assistant

This project turns MyFixit appliance repair guides into a cited search and
diagnostic assistant. The pipeline now includes preprocessing, FAISS vectors,
the repair knowledge graph, hybrid retrieval, optional LLM answer generation,
a FastAPI demo, and a small evaluation harness.

## Run the demo

From this directory, with Python 3.10 or newer:

```bash
python3 -m pip install -r requirements.txt
python3 -m uvicorn src.app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/`. The demo uses the exported graph CSVs when no
Neo4j password is configured. This makes vector, graph, and hybrid **manual
search** available locally. The cached or downloadable
`sentence-transformers/all-MiniLM-L6-v2` model is required for vector/hybrid
queries. The page displays cited answer text when a local or API LLM is configured.

For the local Qwen 7B model installed in Ollama on this Mac:

```bash
export LLM_PROVIDER=ollama
export OLLAMA_MODEL=qwen2.5:7b
python3 -m uvicorn src.app.main:app --host 127.0.0.1 --port 8000
```

Ollama defaults to `http://127.0.0.1:11434`; set `OLLAMA_HOST` if it is served
elsewhere. Ollama runs locally and does not require an API key.
If `.env.local` contains `NEO4J_PASSWORD` and the DLCS DBMS is running, the same
command uses Neo4j automatically. `GET /api/health` reports the selected graph
source and LLM provider.

To use the imported Neo4j graph and OpenAI answer generation:

```bash
export GRAPH_SOURCE=neo4j
export NEO4J_URI=bolt://localhost:7687
export NEO4J_USER=neo4j
export NEO4J_PASSWORD=yourpassword
export LLM_PROVIDER=openai
export OPENAI_API_KEY=yourkey
export OPENAI_MODEL=gpt-4.1-mini
python3 -m uvicorn src.app.main:app --host 127.0.0.1 --port 8000
```

Set `NEO4J_DATABASE` if needed. `GRAPH_SOURCE=csv` explicitly selects the
read-only export. The `OPENAI_MODEL` value can be changed to a model available
to your account. The API key is read from the environment and is never sent to
the browser.

The processes launched from this project also read an optional `.env.local`
file. Put `NEO4J_PASSWORD=...` there if your terminal environment does not
reach the running Codex session. This file is ignored by Git; keep it on this
Mac and restrict its permissions with `chmod 600 .env.local`.

## API

- `GET /api/health`: configured graph source, LLM availability, and index file.
- `POST /api/assist`: `{"question":"How do I check the pump?","model":"Keurig K75","symptom":"water pump is not working","observed_test":"","mode":"hybrid","limit":8,"generate":true}`.
  Returns source steps with manual URLs, plus a cited answer if the LLM is
  configured. An exact model and symptom or repair goal are required before
  answer generation; question-only requests can still search manuals. The API
  asks for missing details, withholds guidance for a model mismatch or
  a guide with conflicting model codes, and keeps sources visible. Retrieved
  procedures are sent to the configured LLM without a separate hazard gate. If no observed test
  result is supplied, it does not present a confirmed diagnosis. With no LLM
  provider, `answer_status` is `unconfigured`; when Ollama is stopped it is
  `llm_unavailable`. Modes are `vector`, `graph`, `hybrid`, `tiered_graph`, and
  `tiered_hybrid`; the demo exposes the same options.
- `GET /docs`: interactive FastAPI schema.

The answer generator first determines whether the question requests a procedure,
an inspection/access path, or an explanation that needs further observations.
It retrieves the complete selected manual and preserves each required source
step verbatim, including every action in compound steps. Access and inspection
answers stop before work on the target component. Unrelated requests and
unsupported parts receive an explicit clarification or insufficient-evidence
response. Missing portions of a guide are not presented as complete procedures.

Qwen selects a short, cited source quotation as the evidence summary. A summary
must preserve a complete source sentence; unsupported wording is withheld and
reported as a source-extraction fallback. Procedural instructions come directly
from the saved manual, so Qwen cannot silently omit screws, change units, or
rewrite a prohibition as an instruction. The answer identifies uncertain faults
and partial replacement guides. There is no external hazard gate. Source
fidelity does not establish that a manual is mechanically correct or compatible
with a device; the source-review findings below still apply.

### Manual audit and new-case evaluation

The [manual audit](data/reports/manual_audit.md) screened all **609 manuals**
and **5,064 steps**. Required fields and step order were complete. One known
disputed meter step remains flagged. The script queued **132 electrical-safety
excerpts**, **17 category-model/title differences**, and **5 distinct model-code
conflicts** for human review; those
counts are screening candidates, not verified defects. The generated
[manual registry](data/evaluation/manual_registry.json) records model labels
and review status.

The [new-case run](data/reports/holdout_evaluation.md) used **16** cases:
other manuals, missing details, a conflicting model, and hazardous requests.
The expected manual appeared in the top five for **12/12** labeled manual cases.
The evaluation records intake status and LLM validation without an external
safety block. These are small, hand-labeled regression tests, not an estimate
of real-world reliability.

## Evaluation

The [10 December grounding and scope regression report](data/reports/grounding_fixes_neo4j.md)
compares the revised answers with independently specified guide boundaries and
the original source text. It includes the original 19 live examples and a
27-step guide. Clarifications, withheld summaries, and source-extraction
fallbacks are counted explicitly.

The [comprehensive evaluation from 2 December 2026](data/reports/comprehensive_evaluation.md)
covers 44 retrieval queries over 33 manuals, 30 API examples, request boundaries,
claim-validator probes, and 19 live Neo4j/Qwen examples. It includes reproducible
issues and raw responses. Structural answer validation is reported separately
from the relevance and completeness issues found through source comparison.

```bash
python3 src/evaluation/run_evaluation.py --graph-source csv
# With local Ollama:
LLM_PROVIDER=ollama python3 src/evaluation/run_evaluation.py --graph-source csv --with-llm
# With Neo4j credentials:
LLM_PROVIDER=ollama python3 src/evaluation/run_evaluation.py --graph-source neo4j --with-llm
python3 -m pytest -q tests
# Screen all source manuals and create a review registry:
python3 src/evaluation/audit_manuals.py
# New device, missing-detail, wrong-model, and safety cases:
python3 src/evaluation/evaluate_holdout.py --graph-source csv
LLM_PROVIDER=ollama python3 src/evaluation/evaluate_holdout.py --graph-source csv --with-llm
```

The first command compares vector, graph, hybrid, tiered graph, and tiered hybrid
Recall@5 and MRR on eight
labeled queries and verifies step IDs and order against the graph export. It
writes [the report](data/reports/evaluation_summary.md) and a JSON version.
`--with-llm` generates hybrid answers by default and checks citation validity,
single-manual repair steps, and ordering using eight evidence steps. Pass
`--answer-modes vector,graph,hybrid,tiered_graph,tiered_hybrid` to generate answers for every mode. For
final answer-quality review, a
person should read each generated answer beside its cited manual text and judge
fault correctness, missing precautions, and usefulness. These eight queries
are a smoke comparison, not a general accuracy estimate.

### Tiered graph experiment

The optional tiered modes use the existing Neo4j graph in two stages: score
manuals using title, problem, component, and other entity matches; then select
steps within several manuals so one guide cannot fill all result slots. The
leading manual is expanded to its nearby steps before Qwen generates an answer.
No database migration or re-import is required.

The [paired DLCS comparison](data/reports/tiered_comparison_neo4j.md) used the
eight original queries and twenty additional queries labeled from manual
titles. Graph-only retrieval improved from **26/28 to 28/28** expected manuals
in the top five, with no regressions in this set. Hybrid retrieval was
**28/28 in both modes**, so tiering did not improve it here. Median local
latency increased from **6.1 to 12.2 ms** for graph-only and **22.6 to
30.5 ms** for hybrid. The [tiered Qwen run](data/reports/tiered_answers_neo4j.md)
passed the same automatic answer checks on **7/8** original queries as the
flat hybrid run; it retained the same known answer-quality limitations.
These small known-manual tests are evidence of a graph-only benefit, not a
general accuracy guarantee. The original hybrid mode remains the demo default.

### Local Neo4j + Qwen evaluation

The [live evaluation report](data/reports/evaluation_neo4j_llm.md) records the
run against the local DLCS Neo4j database and `qwen2.5:7b` in Ollama. Across
eight labeled queries, vector and hybrid retrieval each found the expected
manual in the first five results for 8/8 queries (MRR 1.000); graph retrieval
found it for 7/8 (MRR 0.875). Seven of eight hybrid answers passed the
automatic citation, manual, and step-order checks. The remaining Starbucks
Barista answer was withheld because Qwen recommended replacement using a
flagged meter-reading excerpt after a retry; the API continues to show its
manual sources when this happens.

Manual review found that the Keurig answer still suggests pump replacement
without evidence that the pump failed, and one Starbucks test answer includes
an unrelated de-calcification step. These are answer-quality limitations that
the structural checks do not catch. Review generated guidance against the
linked manuals before relying on it for a repair.

The answer generator uses the highest-ranked manual as its procedure source and
keeps its citations and source order. The search response still shows other
ranked manuals for comparison.
One Starbucks Barista heating-element step contains a disputed meter-reading
interpretation. It is flagged in
[`source_quality_flags.json`](data/evaluation/source_quality_flags.json),
and the answer generator omits that interpretation from its evidence and
rejects replacement advice when the flagged step is present. The demo shows
the source warning and a measurement reference next to the original excerpt.

The Neo4j implementation and local graph adapter are in
[`src/retrieval`](src/retrieval); answer generation is in
[`src/generation`](src/generation); API and demo assets are in
[`src/app`](src/app).
