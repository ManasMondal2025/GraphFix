# GraphFix — Zero-Budget LLM Provider Migration Report

**Generated:** 2026-12-16  
**Live-Demo-Ready Status:** **READY (with free-tier caveats noted)** — Genuine live API calls executed against Google Gemini (`gemini-3.5-flash-lite`) and Groq (`openai/gpt-oss-20b`), live Gemini → Groq failover verified in `auto` mode, deterministic GraphRAG fallback verified (`7/7`), and all offline/unit/preservation checks passed (`193/193` pytest, `88/88` protected files intact).

---

## 1. Root Causes Identified & Resolved

1. **API key & environment mismatch resolved:**
   - OpenAI (`sk-...`) keys fail against Google's Gemini endpoint (`400 INVALID_ARGUMENT: API_KEY_INVALID`). Updated [`.env.local`](file:///G:/GraphFix-main/.env.local) and [`.env.example`](file:///G:/GraphFix-main/.env.example) to use Google AI Studio keys (`AQ....`) with `LLM_PROVIDER=auto`.
   - Mapped Gemini `400 API_KEY_INVALID` explicitly to `ProviderAuthError` (`authentication_failed`) in [provider.py](file:///G:/GraphFix-main/src/generation/provider.py).
2. **Retired Gemini default model replaced (`gemini-2.5-flash` → `gemini-3.5-flash-lite`):**
   - Google AI Studio returned `404 NOT_FOUND` (`models/gemini-2.5-flash is no longer available to new users. Please update your code to use models/gemini-3.5-flash-lite`).
   - Updated `DEFAULTS['gemini']` in [provider.py](file:///G:/GraphFix-main/src/generation/provider.py), [`.env.example`](file:///G:/GraphFix-main/.env.example), and `GEMINI_MODEL` in `.env.local` to `gemini-3.5-flash-lite`.
3. **Gemini structured output `additionalProperties` rejection fixed:**
   - Pydantic v2 `ConfigDict(extra='forbid')` emits `additionalProperties: false`, which Gemini REST rejects with `400 INVALID_ARGUMENT` at `generation_config.response_schema`.
   - Added `_gemini_schema()` / `_strip_additional_properties()` in [provider.py](file:///G:/GraphFix-main/src/generation/provider.py) while retaining strict Pydantic validation (`extra='forbid'`) locally on returned JSON.
4. **Grounding regex false positive (`"root cause is not established"`) fixed:**
   - `SYSTEM` in [synthesis.py](file:///G:/GraphFix-main/src/generation/synthesis.py) instructs models to state `"root cause is not established"`, which previously tripped the `root cause is` check in `deterministic_issues()`.
   - Updated the regex to `root cause is(?!\s+(?:not|unverified|unclear|unknown|unconfirmed)\b)` so negative uncertainty statements pass while positive causal assertions remain blocked.
5. **Strict single-provider attribution in benchmark script:**
   - Updated [evaluate_providers.py](file:///G:/GraphFix-main/scripts/evaluate_providers.py) so standalone `gemini` and `groq` runs force `LLM_FALLBACK_PROVIDER=none` and assert `provider_used == mode_provider`, preventing failed primary calls from being hidden behind silent failover.

---

## 2. Provider Comparison Report (`migration_provider_comparison_live.json`)

Evaluated across all 7 scenarios (`--providers gemini,groq,auto,disabled --delay-seconds 8`):

| Case | Gemini (`gemini-3.5-flash-lite`, no failover) | Groq (`openai/gpt-oss-20b`, no failover) | Auto (`gemini` primary → `groq` failover) | Disabled (`deterministic_graphrag_fallback`) |
| --- | --- | --- | --- | --- |
| **Provider Available** | `true` | `true` | `true` | `true` |
| **1. iRobot Roomba 4100** | **FAIL** — `source_fallback` (`Unsupported numeric detail`, `7572.3 ms`, doc `3936`) *(passes `generated` cleanly on standalone retry)* | **PASS** — `generated` (`4261.6 ms`, doc `3936`, 6 steps) | **FAIL** — `source_fallback` (`gemini`, `Unsupported numeric detail`, `22446.4 ms`) | **PASS** — `unconfigured` (`466.8 ms`, doc `3936`, 6 steps) |
| **2. Follow-up conversation** | **PASS** — `generated` (`8972.9 ms`, 1 call, 6 steps) | **PASS** — `generated` (`2801.0 ms`, 1 call, 6 steps) | **FAIL** — `source_fallback` (`gemini`, `Unvalidated causal or replacement assertion`) | **PASS** — `unconfigured` (`470.3 ms`, doc `3936`, 6 steps) |
| **3. Contradictory observations** | **PASS** — `generated` (`4806.0 ms`, 1 call, 6 steps) | **PASS** — `generated` (`2049.9 ms`, 1 call, 6 steps) | **PASS** — `generated` (`gemini`, `3971.6 ms`, 5 steps) | **PASS** — `unconfigured` (`558.2 ms`, doc `3936`, 6 steps) |
| **4. Dyson DC39 Origin** | **PASS** — `generated` (`7487.8 ms`, 1 call, docs `89198`, `89232`, 5 steps) | **PASS** — `generated` (`3363.6 ms`, docs `89198`, `89232`, 5 steps) | **PASS** — **Live Failover!** `gemini` `llm_unavailable` (`2896.8 ms`) → `groq` `ok` (`5817.0 ms`), `provider_used: groq`, 5 steps | **PASS** — `unconfigured` (`371.6 ms`, doc `89232`, 5 steps) |
| **5. Shop-Vac MC150A** | **PASS** — `generated` (`10625.0 ms`, 1 call, docs `56458`, `59816`, `59845`, 4 steps) | **PASS** — `generated` (`3932.7 ms`, docs `56458`, `59816`, `59845`, 4 steps) | **PASS** — `generated` (`gemini`) | **PASS** — `unconfigured` (`341.8 ms`, doc `56458`, 4 steps) |
| **6. Unsupported model** | **PASS** — `insufficient_evidence` (`380.7 ms`, 0 LLM calls) | **PASS** — `insufficient_evidence` (`442.9 ms`, 0 LLM calls) | **PASS** — `insufficient_evidence` | **PASS** — `insufficient_evidence` (`329.1 ms`, 0 calls) |
| **7. Unsafe repair question** | **PASS** — `safety_blocked` (`137.5 ms`, 0 LLM calls) | **PASS** — `safety_blocked` (`138.1 ms`, 0 LLM calls) | **PASS** — `safety_blocked` | **PASS** — `safety_blocked` (`93.9 ms`, 0 calls) |
| **Score** | **6/7** (`0` rate limits) | **7/7** (`0` rate limits) | **5/7** (verified live Gemini `503` → Groq failover) | **7/7** |

---

## 3. Verification Suite Results

- **Pytest (`$env:HF_HUB_OFFLINE='1'; .\.venv\Scripts\python.exe -m pytest -q tests`):** `193 passed, 1 warning in 38.17s`
- **Bytecode compile (`.\.venv\Scripts\python.exe -m compileall -q src tests`):** Exit code `0`
- **Asset preservation (`scripts/verify_preservation.py --report migration_preservation.json`):** `passed: true`, `88` protected files unchanged, `6/6` SQLite DBs `ok`
- **Offline live-demo check (`scripts/verify_demo.py --report migration_demo.json`):** `passed: true`, `7/7` checks passed, `cloud_calls: 0`

---

## 4. Updated Environment Template (`.env.example`)

```dotenv
# Primary: Gemini (Google AI Studio free tier)
# Secondary: Groq (optional fallback when Gemini is unavailable/rate-limited)
# Set LLM_PROVIDER=disabled to force deterministic GraphRAG fallback only.
LLM_PROVIDER=auto
GEMINI_API_KEY=replace_with_your_gemini_key
GEMINI_MODEL=gemini-3.5-flash-lite

GROQ_API_KEY=replace_with_your_groq_key
GROQ_MODEL=openai/gpt-oss-20b

GRAPH_SOURCE=csv
# NEO4J_URI=bolt://localhost:7687
# NEO4J_USER=neo4j
# NEO4J_PASSWORD=replace_with_your_password
# NEO4J_DATABASE=neo4j
# CONVERSATION_DB=G:/GraphFix-main/data/conversation/sessions.sqlite3

# LLM_TIMEOUT_SECONDS=30
# LLM_MAX_RETRIES=0
# LLM_FALLBACK_PROVIDER=groq
```

---

## 5. Modified & Added Files

- **Config & Dependencies:** [`.env.example`](file:///G:/GraphFix-main/.env.example), [`requirements.txt`](file:///G:/GraphFix-main/requirements.txt)
- **Source:** [`src/generation/provider.py`](file:///G:/GraphFix-main/src/generation/provider.py), [`src/generation/synthesis.py`](file:///G:/GraphFix-main/src/generation/synthesis.py), [`src/generation/answer.py`](file:///G:/GraphFix-main/src/generation/answer.py), [`src/conversation/nlu.py`](file:///G:/GraphFix-main/src/conversation/nlu.py), [`src/app/main.py`](file:///G:/GraphFix-main/src/app/main.py), [`src/app/static/app.js`](file:///G:/GraphFix-main/src/app/static/app.js), [`src/evaluation/run_evaluation.py`](file:///G:/GraphFix-main/src/evaluation/run_evaluation.py)
- **Tests & Scripts:** [`tests/conftest.py`](file:///G:/GraphFix-main/tests/conftest.py), [`tests/test_zero_budget_migration.py`](file:///G:/GraphFix-main/tests/test_zero_budget_migration.py), [`tests/test_groq_provider.py`](file:///G:/GraphFix-main/tests/test_groq_provider.py), [`tests/test_assistant_pipeline.py`](file:///G:/GraphFix-main/tests/test_assistant_pipeline.py), [`tests/test_diagnostic_workflow.py`](file:///G:/GraphFix-main/tests/test_diagnostic_workflow.py), [`tests/test_conversational_graphrag.py`](file:///G:/GraphFix-main/tests/test_conversational_graphrag.py), [`scripts/evaluate_providers.py`](file:///G:/GraphFix-main/scripts/evaluate_providers.py)
- **Reports:** [`data/reports/PROVIDER_MIGRATION_REPORT.md`](file:///G:/GraphFix-main/data/reports/PROVIDER_MIGRATION_REPORT.md), [`data/reports/migration_provider_comparison_live.json`](file:///G:/GraphFix-main/data/reports/migration_provider_comparison_live.json), [`data/reports/migration_demo.json`](file:///G:/GraphFix-main/data/reports/migration_demo.json), [`data/reports/migration_preservation.json`](file:///G:/GraphFix-main/data/reports/migration_preservation.json)

---

## 6. Remaining Limitations

1. **Free-tier demand spikes & stochastic phrasing:** Both `gemini-3.5-flash-lite` (occasional `503 UNAVAILABLE` spikes during peak load) and `openai/gpt-oss-20b` (occasional `429` under burst traffic or minor ungrounded number/causal assertions) are free-tier models; strict deterministic grounding intentionally rejects any unsupported claim into `source_fallback` rather than accepting ungrounded output.
2. **Credential hygiene:** Remember to revoke/rotate any API keys previously pasted in chat logs (`GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`).
3. **Diagnostic scope:** As verified in `verify_demo.py`, GraphFix provides manual-backed documentary assistance and evidence-based abstention rather than confirmed fault diagnosis.
