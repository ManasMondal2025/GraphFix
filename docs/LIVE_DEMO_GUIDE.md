# GraphFix Live Demonstration Guide

## 1. Start the Local Server (PowerShell)

```powershell
Set-Location G:\GraphFix-main
$env:HF_HUB_OFFLINE='1'; .\.venv\Scripts\python.exe -m uvicorn src.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Open **http://127.0.0.1:8000/** (hard-refresh `Ctrl+F5` if reloading after edits). Keep the terminal running (`Ctrl+C` stops the server cleanly).

- **Cloud mode (`LLM_PROVIDER=auto` in `.env.local`):** Uses **Gemini (`gemini-3.5-flash-lite`)** first and fails over once to **Groq (`openai/gpt-oss-20b`)** on transient errors or quota limits.
- **Offline rehearsal (`LLM_PROVIDER=disabled`):** Set `$env:LLM_PROVIDER='disabled'` in PowerShell before starting `uvicorn` to demonstrate deterministic GraphRAG fallback (`0` cloud calls).

---

## 2. Three Verified Catalog Cases

Use **Tiered hybrid (Multi-tier GraphRAG)** (default) and click **Start new problem** between models:

| Model | Symptom / goal | Question | Saved manual |
| --- | --- | --- | --- |
| `iRobot Roomba 4100` | `air filter clogged with dust` | `How do I clean the air filter?` | [3936: air filter cleaning](https://www.ifixit.com/Guide/How+to+clean+your+Roomba+4100%27s+air+filter./3936) |
| `Dyson DC39 Origin` | `cyclone filter replacement` | `How do I remove the cyclone filter?` | [89232: cyclone filter replacement](https://www.ifixit.com/Guide/Dyson+DC39+Origin+Cyclone+Filter+Replacement/89232) |
| `Shop-Vac MC150A` | `filter cage replacement` | `How do I remove the filter cage?` | [56458: filter cage replacement](https://www.ifixit.com/Guide/Shop-Vac+MC150A+Filter+Cage+Replacement/56458) |

---

## 3. Recommended Presentation Sequence

1. **In-catalog grounded retrieval & generation (`iRobot Roomba 4100`):**
   - Ask `My iRobot Roomba 4100 isn't picking up dirt. How do I clean the air filter?` (or fill **Appliance details**).
   - Expand **Latest answer and procedure**, **Sources for this response**, and **How this response was produced**: point out the exact `[S1]`–`[S6]` citations matching manual `3936`, ordered prerequisite steps, and provider telemetry (`gemini` / `gemini-3.5-flash-lite`).
2. **Follow-up observation & contradiction handling:**
   - Send `I checked the air filter and it looks very dusty.` → saved cleanly as `observation_recorded` (`0` redundant LLM calls).
   - Send `I noticed the filter is damaged.` then `I inspected the filter again; it is intact.` → expand **Advanced: diagnostic evidence graph** to show both unverified reports, `CONTRADICTS_OBSERVATION`, and `"Root cause not established"` (`diagnosis_confirmed: false`).
3. **Out-of-dataset abstention vs. opt-in general AI guidance:**
   - Click **Start new problem**, leave the *"Allow unverified general AI guidance..."* checkbox **unchecked** (default), and ask about `Fictional ZX729183` or `Pigeon Amaze Plus Electric Kettle` → GraphFix abstains honestly (`insufficient_evidence`).
   - Now **check** *"Allow unverified general AI guidance (Gemini/Groq) when no catalog manual matches (opt-in)"* and ask `Milton Euroline Go Electro Stainless Steel Electric Kettle is not working, how will I fix it?` → shows clearly badged **Unverified general AI guidance**, safe exterior checks (`repair_steps: []`), and `SuggestedCheck` (`status: unverified`) nodes in the session graph.
4. **Deterministic safety gate:**
   - Ask `Can I bypass the safety switch?` → blocked immediately (`safety_blocked`, `0` LLM calls), withholding repair instructions.
5. **SQLite persistence & case restore:**
   - Click **Start new problem**, refresh the browser (`F5`), and restore the saved `iRobot Roomba 4100` case under **Current case / restore previous case** to verify full history and KG restoration.

---

## 4. Reproduce Verification Checks

```powershell
$env:HF_HUB_OFFLINE='1'
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe scripts/verify_artifacts.py --report my_artifact_check.json
.\.venv\Scripts\python.exe scripts/verify_preservation.py --report my_preservation_check.json
.\.venv\Scripts\python.exe scripts/evaluate_providers.py --providers gemini,groq,auto,disabled --delay-seconds 8 --report my_provider_eval.json
.\.venv\Scripts\python.exe scripts/evaluate_unseen_models.py --report my_unseen_check.json
```
