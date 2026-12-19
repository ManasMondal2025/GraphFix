# Dataset B — Knowledge Graph Dataset
## GraphRAG-Based Home Appliance Diagnostic and Repair Assistance System

**Generated:** 2026-11-05 20:05

---

## 1. What Dataset B Contains

Dataset B is the Knowledge Graph layer of our GraphRAG system.
It is built from the validated MyFixit appliance repair dataset (Dataset A source).

| Metric | Value |
|--------|-------|
| Repair manuals | 609 |
| Repair steps | 5064 |
| Total graph nodes | 6710 |
| Total relationships | 26251 |

---

## 2. Graph Architecture — Entity Types

| Entity Type | Description | Extraction Method |
|-------------|-------------|-------------------|
| Manual | One repair guide | Structured metadata |
| RepairStep | One repair instruction step | Structured metadata |
| Category | Appliance category / hierarchy level | Structured metadata (ancestors) |
| Appliance | Appliance type (e.g., Washing Machine) | Structured metadata (ancestors) |
| Tool | Tool used in a repair step | Structured field (tools_extracted) |
| Part | Replacement part mentioned in text | Keyword pattern matching |
| Component | Structural appliance component | Subject field + keyword matching |
| Problem | Fault, symptom, or error code | Keyword pattern matching |
| RepairAction | Repair verb (remove, replace, etc.) | Candidate actions (validated) |

## 3. Relationship Types

| Relationship | Source → Target | Description |
|-------------|----------------|-------------|
| HAS_STEP | Manual → RepairStep | Manual contains this step |
| NEXT_STEP | RepairStep → RepairStep | Consecutive step in same manual |
| REQUIRES_TOOL | RepairStep → Tool | Step uses this tool |
| REPAIRED_BY | RepairStep → RepairAction | Step performs this action |
| USES_PART | RepairStep → Part | Step mentions this part |
| HAS_COMPONENT | Manual → Component | Manual targets this component |
| HAS_PROBLEM | Manual → Problem | Manual addresses this problem |
| BELONGS_TO_CATEGORY | Manual → Category | Manual belongs to this category |

---

## 4. Output Files

| File | Description |
|------|-------------|
| `nodes.csv` | All graph nodes with properties |
| `relationships.csv` | All relationships with evidence |
| `entities.json` | Detailed entity records (JSON) |
| `relations.json` | Detailed relationship records (JSON) |
| `vector_graph_mapping.csv` | Maps Dataset A chunks to graph steps |
| `extraction_report.json` | Extraction statistics |
| `validation_report.json` | Validation check results |
| `neo4j_constraints.cypher` | Neo4j uniqueness constraints |
| `neo4j_import.cypher` | Neo4j LOAD CSV import script |
| `neo4j_connect.py` | Python Neo4j connection helper |

---

## 5. How to Run the Pipeline

```bash
# From project root:
python src/graph/run_graph_extraction.py
```

---

## 6. How to Import into Neo4j

### Prerequisites
- Neo4j Desktop or Neo4j Community Server 4.x / 5.x installed
- Database created and running

### Steps
```bash
# 1. Set credentials
export NEO4J_URI=bolt://localhost:7687
export NEO4J_USER=neo4j
export NEO4J_PASSWORD=yourpassword

# 2. Copy CSV files to Neo4j import directory
cp data/graph_dataset/nodes.csv /var/lib/neo4j/import/
cp data/graph_dataset/relationships.csv /var/lib/neo4j/import/

# 3. In Neo4j Browser or cypher-shell, run:
#    neo4j_constraints.cypher   (first)
#    neo4j_import.cypher        (second)

# 4. Verify connection
python data/graph_dataset/neo4j_connect.py
```

> **Note:** **Neo4j import has been successfully executed and verified** in instance DLCS (2026.10.1).
> Total nodes in DB: 6,710 | Total relationships in DB: 26,251. See neo4j_import_summary.json.

---

## 7. Dataset A ↔ Dataset B Integration

`vector_graph_mapping.csv` links FAISS vector chunk IDs to graph RepairStep node IDs.

**Current status:** Dataset A (FAISS vector files) was not found in the project directory.
The mapping file is a template with all graph RepairStep node IDs pre-populated.
Once Dataset A is available, fill in the `chunk_id` column using `doc_id + step_id`.

The stable entity ID format for RepairStep nodes is:  `STEP_{doc_id}_{step_id}`

---

## 8. Current Limitations

1. **Dataset A mapping:** Template only — requires Dataset A chunk IDs to complete.
2. **NER not used:** Parts, Components, Problems extracted by keyword patterns. Some false positives and missed entities are expected.
3. **LLM extraction not used:** Complex entity coreference (e.g., "it", "the unit") is not resolved.
4. **Neo4j import completed:** All 6,710 nodes and 26,251 relationships successfully loaded into Neo4j.
5. **Confidence scores:** Keyword-based extractions have confidence=0.70. Manual review recommended before treating as ground truth.

---

## 9. Manual Verification Requirements

- Part and Component entities with confidence < 0.85 should be spot-checked.
- Problem entities (keyword-based) may contain false positives.
- 1 title-based duplicate manual group was flagged during preprocessing.
- Cross-guide step_id reuse (816 step IDs) is expected MyFixit behaviour, not an error.
