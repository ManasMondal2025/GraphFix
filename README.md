<div align="center">

<img src="docs/readme/graphfix-hero.svg" alt="GraphFix — appliance issue to model-matched manuals, knowledge graph and vector similarity retrieval, safety screening, and ordered repair steps with citations" width="100%">

<br>

**Ask about an appliance. Follow the right manual. See the evidence behind every procedure.**

<br>

<img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10 or newer">
<img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI">
<img src="https://img.shields.io/badge/FAISS-Vector%20Search-155E75?style=for-the-badge" alt="FAISS vector search">
<img src="https://img.shields.io/badge/GraphRAG-Model%20Scoped-087E78?style=for-the-badge" alt="Model-scoped GraphRAG">
<img src="https://img.shields.io/badge/SQLite-Case%20Memory-4169E1?style=for-the-badge&logo=sqlite&logoColor=white" alt="SQLite case memory">

<br><br>

[**See the demo**](#demo) · [**Explore the architecture**](#architecture) · [**Get started**](#quick-start) · [**Read the safeguards**](#safeguards) · [**Browse the API**](#api)

</div>

---

<a id="overview"></a>
## ✨ What is GraphFix?

GraphFix is a home-appliance troubleshooting assistant built around **source-backed repair guidance**. It combines a manual-scoped knowledge graph, semantic search, a conversational case record, and an independent safety gate. The answer can cite ordered steps from a matching guide, ask for a missing model, withhold hazardous procedures, or abstain when the catalog has no support.

The application does **not** confirm physical faults. User observations stay unverified, and a repair guide is not treated as a causal diagnosis.

| Knowledge asset | In this project |
| --- | ---: |
| Repair manuals | **609** |
| Validated repair steps | **5,064** |
| Source categories | **226** |
| Repair graph | **6,710 nodes · 26,251 relationships** |
| Vector index | **5,064 MiniLM embeddings · 384 dimensions** |

<a id="demo"></a>
## 🎬 See a grounded answer

<p align="center">
  <img src="docs/graphfix_ui_cited_answer.png" alt="GraphFix answer showing cited Roomba 4100 air-filter steps and uncertainty" width="86%">
  <br>
  <sub>Captured from a saved Roomba 4100 case. Step citations stay beside the procedure, and the interface says when the root cause is not established.</sub>
</p>

<details>
<summary><strong>Explore the case memory and safety notice</strong></summary>

<p align="center">
  <img src="docs/graphfix_ui_case_history.png" alt="GraphFix case selector restoring a Roomba 4100 case" width="80%">
  <br><sub>Saved cases can be restored after a page reload.</sub>
</p>

<p align="center">
  <img src="docs/graphfix_ui_safety_notice.png" alt="GraphFix policy notice withholding hazardous repair instructions" width="90%">
  <br><sub>Hazardous instructions are replaced by a policy notice, separate from manual evidence.</sub>
</p>

</details>

### A real project example

> **User:** “How do I clean the air filter?”  
> **Model:** iRobot Roomba 4100  
> **Matched source:** [Roomba 4100 air-filter guide](https://www.ifixit.com/Guide/How+to+clean+your+Roomba+4100%27s+air+filter./3936)  
> **Cited step S1:** “Slide out back bin by pressing the unmarked button on top of the Roomba.”  
> **Follow-up:** “I checked the air filter and it looks very dusty.”

The follow-up is saved as a **user report**. It does not turn into a confirmed component failure.

<a id="features"></a>
## 🌟 What the assistant does

| | Capability | What the user sees |
| :---: | --- | --- |
| 🎯 | **Model-aware retrieval** | Procedures are withheld when model identity is missing, ambiguous, or incompatible. |
| 🧭 | **Multi-tier GraphRAG** | Manual-first ranking, bounded graph traversal, and vector/graph rank fusion. |
| 📎 | **Cited procedures** | Original step order and links to the source manual. |
| 🛡️ | **Independent safety gate** | Risky procedures are blocked before a cloud answer is requested. |
| 💬 | **Persistent cases** | Follow-ups, contradictions, new problems, and previous cases survive reloads. |
| 🔁 | **Provider continuity** | Gemini, one Groq failover, then a deterministic source-based fallback. |
| 🧩 | **Opt-in general checks** | Unsupported appliances can receive clearly labeled, safety-screened unverified checks. |

<a id="architecture"></a>
## 🏗️ Architecture

The **repair graph** is a read-only shared source. The **case graph** is a separate record of one user's observations, messages, and cited evidence.

```mermaid
flowchart LR
  subgraph Build["Knowledge preparation"]
    A["MyFixit guides"] --> B["Clean · deduplicate · annotate"]
    B --> C[("Validated steps")]
    C --> V[("FAISS vectors")]
    C --> G[("Repair graph<br/>CSV or Neo4j · read only")]
  end

  subgraph Run["Conversation"]
    U["Question · model · symptom<br/>reported check · opt-in"] --> I["Case context<br/>early hazard check<br/>model identity"]
    I --> R["Tiered retrieval<br/>scoped manuals + bounded traversal"]
    V --> R
    G --> R
    R --> H{"Evidence and<br/>safety gate"}
    H -- "unsafe or unsupported" --> W["Referral · clarification<br/>or abstention"]
    H -- "supported" --> P["Gemini → Groq<br/>→ source fallback"]
    P --> Q["Citation · claim<br/>and order checks"]
    Q --> O["Cited answer<br/>and next question"]
    O --> D[("SQLite case graph<br/>and messages")]
    D -. "restore" .-> I
  end

  classDef source fill:#e8f5f1,stroke:#087e78,color:#102c35;
  classDef case fill:#fceee7,stroke:#d66b4b,color:#102c35;
  class V,G,C source;
  class D case;
```

### Why tiered hybrid retrieval?

| View | Contribution |
| --- | --- |
| **Vector** | Finds semantically relevant steps when the question uses different wording. |
| **Graph** | Follows real manual, component, tool, and step relationships. |
| **Tiered hybrid — default** | Filters by model, selects manuals, traverses a bounded subgraph, then fuses vector and graph ranks. |

For comparison or research, the API also supports `vector`, `graph`, `hybrid`, and `tiered_graph`. Traversal navigates **documentary links**; it does not infer a physical cause.

<a id="quick-start"></a>
## 🚀 Quick start

**Requirements:** Python 3.10+, the included vector and graph assets, and internet access on the first run if the MiniLM encoder is not already cached. Cloud API keys are optional. The project is configured for one local server worker because case locks are process-local.

<details open>
<summary><strong>macOS / Linux</strong></summary>

```bash
cd /path/to/GraphFix-main
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env.local
python -m uvicorn src.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

</details>

<details>
<summary><strong>Windows PowerShell</strong></summary>

```powershell
Set-Location C:\path\to\GraphFix-main
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env.local
python -m uvicorn src.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

</details>

Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)**. The API explorer is at **[/docs](http://127.0.0.1:8000/docs)**.

> [!NOTE]
> The checked-in FAISS index and embeddings do not include the MiniLM model weights. The first retrieval may download the encoder into `data/model_cache/`. Set `HF_HUB_OFFLINE=1` only after the model is cached. A cloud-free answer path is available by setting `LLM_PROVIDER=disabled` in `.env.local`.

### Choose an inference mode

| Mode | Configuration | Behavior |
| --- | --- | --- |
| **Automatic** | Add Gemini and optionally Groq keys to `.env.local`; keep `LLM_PROVIDER=auto` | Gemini first, Groq once if service fails, then source fallback. |
| **Offline answer generation** | Set `LLM_PROVIDER=disabled` after caching MiniLM | No cloud call; documented steps are composed from retrieved sources. |
| **Optional local model** | Run Ollama and set `LLM_PROVIDER=ollama` on the server | Local model path, still subject to intake and safety checks. |

Keep `.env.local` private. The health endpoint reports configuration readiness; it does not contact a provider to prove availability.

<a id="try-it"></a>
## 🧪 Try a short conversation

1. Ask: **“My iRobot Roomba 4100 is not picking up dirt. How do I clean the air filter?”**
2. Open the answer and manual sources. Compare the numbered citations with the linked guide.
3. Reply: **“I checked the air filter and it looks very dusty.”** The report stays unverified in the case graph.
4. Start a new problem, then use **Current case / restore previous case** to return to the saved Roomba case.

For an unsupported model, GraphFix abstains by default. The **unverified general AI guidance** checkbox is off until the user explicitly enables it.

<a id="safeguards"></a>
## 🛡️ Evidence and safety boundaries

<details>
<summary><strong>What releases a manual procedure?</strong></summary>

- An exact catalog model match or a source-backed, expert-reviewed compatibility record.
- A matching, sufficiently clear manual with no blocking source-quality concern.
- A safety assessment that permits the selected procedure.

The production compatibility catalog currently contains **no approved cross-model records**. Similar names do not authorize cross-model steps.

</details>

<details>
<summary><strong>What happens when a hazard is detected?</strong></summary>

The policy checks the user context and selected manual before generation, and screens displayed excerpts and generated general checks. It covers selected patterns for live or stored electricity, gas, refrigerant, fire, water near electricity, moving parts, microwave internals, and safety-interlock bypass. A block withholds procedural text and presents a separate policy notice and professional referral.

Pattern screening can miss phrasing and can overblock. It does **not** certify a repair as safe.

</details>

<details>
<summary><strong>Can GraphFix diagnose a failed component?</strong></summary>

A documented component is not a confirmed fault. User observations remain unverified, and a fault hypothesis requires a source-backed, expert-approved diagnostic rule. The production rule catalog currently has **no approved causal rules**; GraphFix does not automatically confirm root causes.

</details>

<a id="api"></a>
## 🔌 API at a glance

<details>
<summary><strong>Show the main endpoints</strong></summary>

| Route | Use |
| --- | --- |
| `GET /api/health` | Configuration and asset readiness |
| `POST /api/session` | Create a session |
| `GET /api/session/{session_id}` | Active case, saved cases, and recent messages |
| `POST /api/chat` | Main conversational assistance |
| `POST /api/case/new` | Start another problem |
| `POST /api/case/restore` | Restore a saved problem |
| `GET /api/session/{session_id}/case/{case_id}/graph` | Read the case evidence graph |
| `POST /api/assist` | Stateless assistance endpoint |

`/api/chat` accepts a question plus optional model, symptom, reported check, retrieval mode, provider choice, and general-guidance opt-in. See the local [interactive API explorer](http://127.0.0.1:8000/docs) for the request schema.

</details>

<details>
<summary><strong>Use an existing Neo4j graph instead of local CSV</strong></summary>

The default graph source is read-only CSV. For an already imported compatible Neo4j graph, set these values in `.env.local`:

```dotenv
GRAPH_SOURCE=neo4j
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_password
NEO4J_DATABASE=neo4j
```

The per-case SQLite graph remains separate regardless of the shared graph source.

</details>

<a id="project-map"></a>
## 🗂️ Project map

| Location | Purpose |
| --- | --- |
| [`src/app/`](src/app/) | FastAPI application and browser interface |
| [`src/retrieval/`](src/retrieval/) | Vector, graph, hybrid, and tiered retrieval |
| [`src/generation/`](src/generation/) | Provider selection, grounding, and safety policy |
| [`src/conversation/`](src/conversation/) | Turn understanding and saved case graphs |
| [`src/preprocessing/`](src/preprocessing/) | Step cleaning, annotation, and validation |
| [`data/`](data/) | Processed steps, vector index, repair graph, and diagnostic catalogs |
| [`docs/`](docs/) | Architecture, policy, demo, and project reports |
| [`tests/`](tests/) | Offline unit and integration tests |

Run the offline test suite with `python -m pytest -q tests`. Raw MyFixit source files and cloud model credentials are not bundled in this folder. One preprocessing test requires the original raw `Appliance.json` at its expected dataset path; without that file, that test fails while the remaining tests can run from the included assets.

<a id="read-more"></a>
## 📚 Read more

- [Architecture and storage](docs/ARCHITECTURE.md)
- [Multi-tier GraphRAG](docs/MULTI_TIER_GRAPH_RAG.md)
- [Diagnostic evidence rules](docs/DIAGNOSTIC_ENGINE.md)
- [Model compatibility](docs/MODEL_COMPATIBILITY.md)
- [Safety policy](docs/SAFETY_POLICY.md)
- [Live demo guide](docs/LIVE_DEMO_GUIDE.md)
- [Project report](docs/FINAL_PROJECT_REPORT.md)
- [Presentation source](GraphFix_Presentation.tex) and [Overleaf bundle](GraphFix_Presentation_Overleaf.zip)

<p align="center"><sub>GraphFix helps readers navigate repair documentation. Verify the appliance label and original guide before acting; use a qualified professional for hazardous work.</sub></p>
