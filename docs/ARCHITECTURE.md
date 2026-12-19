# GraphFix architecture, API boundaries and diagnostic graph schema

## Data flow and immutability

Raw MyFixit JSONL ? existing extraction/cleaning/deduplication/annotation ? validated
steps ? existing entity/relationship exports and step chunks ? normalized MiniLM
embeddings + FAISS. Runtime retrieval reads these artifacts; CSV is read-only and
Neo4j runtime Cypher contains reads only. No case module imports a graph writer.

User message ? session ownership check and per-session lock ? sticky case facts ?
bounded retrieval query ? existing ranking/manual selection ? intake compatibility
checks and deterministic hazard assessment of the selected expanded manual ?
Gemini primary (`google-genai`) / Groq secondary failover (`httpx`) / optional Ollama
completion, or deterministic GraphRAG fallback (plus opt-in unverified out-of-dataset
general guidance when enabled) ? schema, citation and source-order/claim validation ?
persisted case graph and assistant message ? frontend rendering.

The public generation function also applies the hazard gate, protecting CLI callers.
Low-level `compose_answer` is a source-composition primitive; callers must use the
public boundary to obtain the safety policy. Raw retrieval functions return research
source text, not approved repair guidance.

## Storage

Existing schema is extended through use of its reserved JSON columns; no destructive
migration was needed. Connections enable SQLite foreign keys, use a 15-second busy
timeout, commit/rollback through context managers and always close.

| Table | Key and relationships | Stored information |
|---|---|---|
| sessions | session_id UUID; active_case_id points to a case | created/updated timestamps |
| cases | case_id UUID; session_id foreign key | appliance, model, primary_symptom, observations JSON, fault_hypotheses JSON, confirmed_fault, graph_state JSON, summary, lifecycle status, timestamps |
| messages | incrementing message_id; session_id and case_id foreign keys | role, text, timestamp |

Message insertion additionally checks the composite session/case ownership relation.
Graph persistence validates its schema, unique IDs, case prefix and edge endpoints.
Restore also verifies ownership. No HTTP endpoint accepts raw graph writes.
Starting a new case closes the previous lifecycle record without changing its graph.
Restoring reactivates it. A user turn is saved before retrieval, so provider/retrieval
failure does not silently erase input. Graph updates and messages are individually
transactional; the network call is never held inside a database transaction.

Session IDs are unguessable bearer capabilities for a localhost application. They
are not authentication identities. Use one uvicorn worker: fixed striped locks
serialize chat/new/restore operations without an unbounded lock registry. A remote
multi-user deployment would require authentication, ownership bound to identities,
CSRF/origin controls, request throttling and cross-process turn coordination.

## Graph JSON (version 1)

Root fields: `case_id`, `version`, `state`, `nodes`, `edges`, `next_question`,
`diagnosis_confirmed` (literal false).

Node fields: `id` (case-prefixed deterministic hash), `type`, `label`, `provenance`,
`status`, `data`. Edge fields: `source`, `target`, `type`, `provenance`.

Types are Appliance, Brand, Model, Symptom, Observation, DiagnosticTest, TestResult,
FaultHypothesis, Component, ManualEvidence, RepairStep, SafetyConstraint,
PendingQuestion, DiagnosticRule, and SuggestedCheck (out-of-dataset opt-in general
AI checks marked `provenance='llm_unverified_general_guidance'`, `status='unverified'`).
Relationships include HAS_BRAND, HAS_MODEL, HAS_SYMPTOM, HAS_OBSERVATION,
AFFECTS_COMPONENT, SUPPORTS_HYPOTHESIS, CONTRADICTS_HYPOTHESIS,
SUPERSEDES_OBSERVATION, TESTS_COMPONENT, PRODUCES_RESULT, DOCUMENTED_BY,
HAS_REPAIR_STEP, PRECEDES, REQUIRES_PRECAUTION, NEEDS_CLARIFICATION,
ASKED_CLARIFICATION, UNVERIFIED_AI_CHECK, and MENTIONS_COMPONENT.

Manual nodes retain doc_id and source_url. Steps retain original step_id, manual,
order, quality flag and text unless withheld. PRECEDES is created only for adjacent
orders within the same manual. A blocked turn removes procedural text from the
case graph while retaining provenance.

GraphFix C derives documented Component nodes from the extracted graph vocabulary. FaultHypothesis nodes require an approved, applicable diagnostic rule and relevant case reports. DiagnosticRule nodes retain review/version/source data. EVALUATED_BY links hypotheses to those records; user reports remain unverified. Legacy title-derived hypotheses are retained as inactive audit history. See [Diagnostic engine](DIAGNOSTIC_ENGINE.md).

Bounded manual-scoped traversal is implemented in retrieval/traversal.py and integrated into the two tiered modes. A read-only adapter supplies real edges; shared categories/tools never permit cross-manual expansion outside the selected scope. Per-hit traces expose budgets, edges and truncation. Normal hybrid remains the default. See [Traversal](MULTI_TIER_GRAPH_RAG.md).

Model compatibility is a separate reviewed data catalog. Only source-backed approved records can expand identity scope or authorize cross-model intake. Catalogs are currently empty; no manufacturer equivalences or causal rules were inferred from manual titles.

Question selection requests missing intake facts, then uses unanswered reviewed condition questions or a generic request for already-observed behavior. It does not invent instrument tests. Case closure remains a separate lifecycle state; no automatic confirmed diagnosis is possible.

## Provider and grounding

`provider.py` loads `.env.local` with environment precedence and centralizes defaults
with zero `openai` SDK dependencies:
- **Primary (`gemini`):** Official `google-genai` SDK (`GEMINI_MODEL`, default
  `gemini-3.5-flash-lite`) with JSON MIME mode and `_gemini_schema()` stripping
  `additionalProperties` for Gemini REST compatibility while keeping strict Pydantic
  validation locally.
- **Secondary (`groq`):** Direct `httpx` REST client against Groq's chat completions
  endpoint (`GROQ_MODEL`, default `openai/gpt-oss-20b`).
- **Failover & deterministic fallback:** `LLM_PROVIDER=auto` tries Gemini first and fails
  over once to Groq on quota/429, `400 API_KEY_INVALID`, timeout, `503` service errors,
  or malformed responses — never failing over to bypass safety or grounding rejection.
  If all cloud providers fail or `LLM_PROVIDER=disabled`, `deterministic_fallback_answer()`
  returns ordered manual steps from GraphRAG with source citations. Health reports
  configuration only; provider errors produce sanitized text.

The LLM selects a complete sentence from the scoped source. The application retains
original procedural sentences, prerequisites, units, order and prohibitions. An
invalid quotation is withheld and explicitly marked as a source-extraction fallback.
Procedures from multiple manuals cannot be combined. Source disputes and model
compatibility checks remain in the original generation pipeline.

## Independent safety policy

Versioned regex rules screen both the user context and the expanded selected manual
for live/mains electricity, stored energy, gas, refrigerant, microwave internals,
fire/overheating, water/electricity, mechanical hazards, internal electrical work
and bypassing interlocks. The policy is intentionally conservative and can overblock.
A block prevents generation, strips procedural excerpts and presents a professional
referral. Unselected sources are separately screened before display. Missing/model-
mismatched intake returns references only. Policy notices have their own provenance;
they are never represented as a manual quotation or assigned a manual citation.

## Frontend and verification

The original vanilla HTML/CSS/JavaScript UI now initializes session restoration,
shows active-case message history, offers empty new cases and previous-case restore,
and renders actual persisted graph nodes/edges in expandable groups. It uses text
nodes rather than untrusted HTML and limits source links to HTTP(S). Safety is visibly
separate; no unconfirmed hypothesis has a success/confirmed label.

Automated browser smoke verification drives the real form, observes graph/history,
creates and restores a case, reloads and verifies persistence. Its local proxy adds
only a test driver to the served HTML; no application asset is modified.


## Current revision

See [Final Project Report](FINAL_PROJECT_REPORT.md) and [live demo guide](LIVE_DEMO_GUIDE.md).
