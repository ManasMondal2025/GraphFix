# Multi-Tier GraphRAG Based Intelligent Diagnostic and Repair Assistance System for Home Appliances (GraphFix) — Final Project Report

**Date:** 2026-12-17  
**Workspace:** `G:\GraphFix-main`  
**Status:** **Completed & Verified** (`198 passed` tests, `7/7` live `auto` provider evaluation, live Chrome E2E verified, `88/88` protected assets intact)

---

> **Workspace update (19 December 2026):** Superseded run reports, five browser/live smoke databases, and two unused architecture images were removed during cleanup. The verification counts below describe the 17 December 2026 report snapshot; they are not a current file inventory. The active session database and cited report artifacts remain.

## 1. Project Overview

GraphFix is an interactive, evidence-grounded home-appliance diagnostic and repair assistance system combining **FAISS dense vector search**, a **multi-tier Knowledge Graph (CSV / Neo4j)**, **bounded graph traversal**, **zero-budget cloud LLM inference**, **persistent SQLite case/session graphs**, and **deterministic safety & grounding guardrails**.

Users can:
1. Enter an appliance/model or describe a problem in natural language through the web UI (`http://127.0.0.1:8000`).
2. Receive manual-backed, step-ordered repair instructions with clickable iFixit source citations (`[S1]`–`[Sn]`).
3. Report follow-up observations (including contradictory observations) tracked per-case in SQLite without fabricating causes.
4. Restore prior cases across browser reloads and switch between active problems.
5. Optionally enable **unverified general AI troubleshooting** (opt-in checkbox, unchecked by default) for out-of-dataset appliances or unknown models, strictly separated from catalog manual steps and safety-screened before and after generation.

---

## 2. Dataset & Multi-Tier Knowledge Assets (Verified Intact)

All core datasets and indexes passed integrity and validation checks (`scripts/verify_artifacts.py`, `data/reports/migration_artifacts.json`, `data/graph_dataset/validation_report.json`):

- **Processed Repair Steps (`data/processed/`):** `5,064` validated steps across `609` manuals and `226` appliance categories (`data/vector_dataset/chunks_metadata.json`).
- **Vector Index (`data/vector_dataset/`):** `5,064 × 384` `float32` embeddings generated with `sentence-transformers/all-MiniLM-L6-v2` inside FAISS `IndexFlatIP` (`vector_graph_mapping.csv` fill rate `1.0` across `5,064` rows).
- **Knowledge Graph (`data/graph_dataset/`):** `6,710` nodes (`REPAIR_STEP`: `5,064`, `MANUAL`: `609`, `COMPONENT`: `351`, `CATEGORY`: `264`, `TOOL`: `170`, `PROBLEM`: `100`, `PART`: `57`, `APPLIANCE`: `52`, `REPAIR_ACTION`: `43`) and `26,251` relationships (`REPAIRED_BY`: `7,096`, `HAS_STEP`: `5,064`, `NEXT_STEP`: `4,455`, `HAS_PROBLEM`: `2,456`, `USES_PART`: `2,456`, `REQUIRES_TOOL`: `2,373`, `BELONGS_TO_CATEGORY`: `1,809`, `HAS_COMPONENT`: `542`; `13` automated validation checks passed with `0` errors).
- **Asset Preservation (`scripts/verify_preservation.py`):** `88/88` protected files unchanged and `6/6` SQLite databases (`browser-smoke-final.sqlite3`, `browser-smoke.sqlite3`, `graphfix-c-browser.sqlite3`, `live-smoke.sqlite3`, `revision-browser.sqlite3`, `sessions.sqlite3`) passed `PRAGMA integrity_check` (`ok`).

---

## 3. Core Engineering Features Implemented

| Subsystem | Key Modules | Behavior Implemented |
| --- | --- | --- |
| **Zero-Budget LLM Providers** | `src/generation/provider.py` | Gemini (`google-genai`, default `gemini-3.5-flash-lite`) as primary with `_gemini_schema()` stripping `additionalProperties` for Gemini REST compatibility; Groq (`httpx`, `openai/gpt-oss-20b`) as single-hop secondary failover on quota, timeout, `400 API_KEY_INVALID` (`ProviderAuthError`), `503` service unavailability, or malformed responses. Zero `openai` SDK dependencies. |
| **Call-Budget Reduction & Grounding** | `src/conversation/nlu.py`, `src/generation/synthesis.py` | `should_skip_llm_nlu()` skips redundant NLU calls when structured inputs or clear follow-ups already suffice; report-only follow-ups take `observation_recorded` without repeat LLM calls. `SYSTEM` enforces `S`-prefixed step citations without ungrounded numeric counts; `deterministic_issues()` enforces strict citation, numeric, and non-causal grounding. |
| **Deterministic GraphRAG Fallback** | `src/generation/answer.py` | `deterministic_fallback_answer()` preserves the original query, runs FAISS + Multi-Tier GraphRAG retrieval, preserves manual step order and source links, and displays an explicit AI-unavailable notice without fabricating diagnoses. |
| **Catalog Identification & Out-of-Dataset Option 2** | `src/app/identification.py`, `src/generation/answer.py`, `src/conversation/diagnostic.py`, `src/app/main.py`, `src/app/static/` | `DESCRIPTOR_NOISE` prevents generic adjectives (`electric`, `plus`, `stainless`, etc.) from matching unrelated catalog models. Unverified general AI guidance is **opt-in** (`allow_general_guidance=False` default; UI checkbox unchecked by default); when enabled on out-of-dataset queries, `generate_general_ai_guidance()` keeps `repair_steps=[]`, filters each check through `assess_safety()`, and writes `SuggestedCheck` / `Component` KG nodes tagged `provenance='llm_unverified_general_guidance'`, `status='unverified'`. |
| **Multi-Tier GraphRAG & Case Persistence** | `src/retrieval/`, `src/conversation/store.py` | Supports `tiered_hybrid` (default), `tiered_graph`, `hybrid`, `vector`, and `graph`; bounded identity-constrained traversal; contradiction-aware unverified observation nodes (`CONTRADICTS_OBSERVATION`, `SUPERSEDES_OBSERVATION`); SQLite persistence across reloads. |
| **Safety Boundaries** | `src/generation/safety.py`, `src/generation/guardrails.py` | Deterministic hazard gate (`policy_version='2'`) blocks live electricity, stored energy, gas, refrigerant, fire, water/electricity, internal electrical work, and safety-switch bypasses before any LLM call and screens generated outputs. |

---

## 4. Verification Evidence (Current Final State)

| Verification Check | Command / Script | Result | Report / Details |
| --- | --- | --- | --- |
| **Full Automated Test Suite** | `$env:HF_HUB_OFFLINE='1'; .\.venv\Scripts\python.exe -m pytest -q tests` | **198 passed**, 1 telemetry deprecation warning (`32.05s`) | Covers GraphRAG traversal, NLU, zero-budget migration, `DESCRIPTOR_NOISE` out-of-dataset isolation, Option 2 safety filtering, SQLite persistence |
| **Live `auto` Provider Evaluation (7 Cases)** | `scripts/evaluate_providers.py --providers auto --delay-seconds 6 --report auto_provider_check.json` | **7/7 PASSED** (`0` rate limits; Gemini `gemini-3.5-flash-lite` primary) | `data/reports/auto_provider_check.json` |
| **Multi-Provider Live Baseline** | `scripts/evaluate_providers.py --providers gemini,groq,auto,disabled --delay-seconds 8 --report migration_provider_comparison_live.json` | **Groq:** `7/7`, **Disabled:** `7/7`; verified live `gemini` `503` → `groq` failover on Dyson DC39 Origin | `data/reports/migration_provider_comparison_live.json`, `data/reports/PROVIDER_MIGRATION_REPORT.md` |
| **Live Chrome E2E Browser Test** | Headless Google Chrome against live `uvicorn` (`gemini-3.5-flash-lite`) | **PASSED** (`#allow-general-guidance` unchecked by default; Roomba 4100 6 steps; follow-up saved; `CONTRADICTS_OBSERVATION` edge; `#new-case` reset, reload & SQLite restore) | All `6` displayed steps & `[S1]`–`[S6]` hrefs matched `doc_id 3936` in `chunks_metadata.json` (`18605`–`18613`) verbatim |
| **Live Out-of-Dataset Option 2 Check** | Tested against live Gemini with `"Pigeon Amaze Plus Electric Kettle"` & `"Milton Euroline Go Electro Stainless Steel Electric Kettle"` | **PASSED** (`insufficient_evidence` when unchecked; `unverified_ai_guidance` with `4` safe exterior checks when opted in) | Verified in browser UI & `TestClient` |
| **Protected Assets & SQLite Integrity** | `scripts/verify_preservation.py --report migration_preservation.json` | **PASSED** (`88/88` unchanged, `6/6` SQLite DBs `ok`) | `data/reports/migration_preservation.json` |
| **Vector & Graph Artifacts** | `scripts/verify_artifacts.py --report migration_artifacts.json` | **PASSED** (`6/6` checks `PASS`) | `data/reports/migration_artifacts.json` |
| **Bytecode Compilation** | `.\.venv\Scripts\python.exe -m compileall -q src tests` | **PASSED** (`exit code 0`) | Clean compilation |

---

## 5. Clean Documentation Structure (`docs/`)

- `docs/FINAL_PROJECT_REPORT.md` — Complete verified project report (this file).
- `docs/ARCHITECTURE.md` — Data flow, API endpoints, provider chain, and session diagnostic graph schema.
- `docs/MULTI_TIER_GRAPH_RAG.md` — 5 retrieval modes and bounded traversal design.
- `docs/DIAGNOSTIC_ENGINE.md` — Reviewed rule schema, case evidence, and observation reconciliation.
- `docs/MODEL_COMPATIBILITY.md` — Catalog model resolution, `DESCRIPTOR_NOISE`, and compatibility boundaries.
- `docs/SAFETY_POLICY.md` — Deterministic hazard policy (`policy_version='2'`).
- `docs/LIVE_DEMO_GUIDE.md` — PowerShell launch and step-by-step demonstration script.
- `docs/references/` — 3 research PDFs (`2024(Q3 &Q4).pdf`, `A GraphRAG Approach to query-Focused summerization .pdf`, `Knowledge‑Graph‑Driven Fault Diagnosis Methods for Intelligent Production Lines.pdf`).

---

## 6. Workspace Organization Summary

- Removed **21** leaked browser-smoke temp Chrome profiles, `0`-byte stubs, `.DS_Store` files, duplicate root archives (`GraphFix_Source_Review.zip`, `MyFixit-Dataset-master.zip`), obsolete `test_groq.py`, stale root Week-2 copies (`appliance_repair_steps_clean.*`), and `10` superseded checkpoint markdown files in `docs/` (over **278 MB** freed while preserving all `88` protected files and named backup snapshots).
- Organized PDFs under `docs/references/` and `Week2_Appliance_Preprocessing.ipynb` under `notebooks/`.

---

## 7. Known Boundaries & Limitations

1. **Documentary & General Assistance Only:** Retrieved manuals establish documented procedure steps; reviewed causal rules (`data/diagnostic/rules.json`) and compatibility records (`data/diagnostic/compatibility.json`) remain intentionally empty unless expert-reviewed records are added. Out-of-dataset Option 2 outputs are opt-in, explicitly labeled `unverified`, and never mixed with catalog `repair_steps`.
2. **Free-Tier Provider Variability:** Google `gemini-3.5-flash-lite` can occasionally return transient `503 UNAVAILABLE` spikes during peak load (handled via single-hop failover to Groq, then deterministic GraphRAG fallback).
3. **Credential Hygiene:** Keep `.env.local` private and rotate any API keys previously shared in chat logs.
