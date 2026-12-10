"""
run_graph_extraction.py
-----------------------
Master pipeline for Dataset B — Knowledge Graph Dataset.

Usage:
    python src/graph/run_graph_extraction.py

Runs all phases:
  1. Load validated step records
  2. Extract entities (9 types)
  3. Extract relationships (8 types)
  4. Export nodes.csv, relationships.csv, entities.json, relations.json
  5. Generate vector_graph_mapping.csv
  6. Validate the graph
  7. Generate Neo4j import scripts
  8. Generate reports
"""

import json
import logging
import sys
from datetime import datetime
from pathlib import Path

# Allow imports from this directory
_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

from graph_config import (
    VALIDATED_JSON, GRAPH_DIR, GRAPH_LOG,
    NODES_CSV, RELATIONSHIPS_CSV, ENTITIES_JSON, RELATIONS_JSON,
    MAPPING_CSV, EXTRACTION_REPORT, VALIDATION_REPORT,
    NEO4J_CONSTRAINTS, NEO4J_IMPORT, GRAPH_README,
)
from extract_entities    import extract_all_entities
from extract_relationships import extract_all_relationships
from export_graph        import (
    export_nodes_csv, export_relationships_csv,
    export_entities_json, export_relations_json,
    export_vector_graph_mapping,
)
from validate_graph      import validate_graph
from neo4j_export        import (
    generate_constraints, generate_import_script, generate_neo4j_connection_script
)
from generate_reports    import generate_extraction_report, generate_validation_report


# ─── Logging ─────────────────────────────────────────────────────────────────

def setup_logging():
    GRAPH_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(GRAPH_LOG, encoding="utf-8"),
        ],
    )


# ─── Pipeline steps ───────────────────────────────────────────────────────────

def step1_load(logger):
    logger.info("=" * 60)
    logger.info("STEP 1: Loading validated records from %s", VALIDATED_JSON)

    if not VALIDATED_JSON.exists():
        logger.error("FATAL: Validated JSON not found at %s", VALIDATED_JSON)
        sys.exit(1)

    with open(VALIDATED_JSON, "r", encoding="utf-8") as f:
        records = json.load(f)

    logger.info("Loaded %d step records", len(records))

    # Verify structure
    sample = records[0]
    required = {"doc_id", "step_id", "title", "text_clean", "url"}
    missing = required - set(sample.keys())
    if missing:
        logger.error("Missing expected fields in source: %s", missing)
        sys.exit(1)

    unique_manuals = len({r["doc_id"] for r in records})
    logger.info("Unique manuals: %d | Total steps: %d", unique_manuals, len(records))
    return records


def step2_extract_entities(records, logger):
    logger.info("=" * 60)
    logger.info("STEP 2: Extracting entities")
    entities = extract_all_entities(records)
    skipped = entities.pop("skipped", [])
    return entities, skipped


def step3_extract_relationships(records, entities, logger):
    logger.info("=" * 60)
    logger.info("STEP 3: Extracting relationships")
    rel_result = extract_all_relationships(records, entities)
    return rel_result["relationships"], rel_result.get("skipped", [])


def step4_export(entities, relationships, logger):
    logger.info("=" * 60)
    logger.info("STEP 4: Exporting graph files")
    GRAPH_DIR.mkdir(parents=True, exist_ok=True)

    n_nodes = export_nodes_csv(entities)
    n_rels   = export_relationships_csv(relationships)
    n_ents   = export_entities_json(entities)
    n_rjson  = export_relations_json(relationships)

    logger.info("nodes.csv          : %d rows", n_nodes)
    logger.info("relationships.csv  : %d rows", n_rels)
    logger.info("entities.json      : %d records", n_ents)
    logger.info("relations.json     : %d records", n_rjson)
    return n_nodes, n_rels


def step5_mapping(entities, logger):
    logger.info("=" * 60)
    logger.info("STEP 5: Generating vector-graph mapping")
    mapping_stats = export_vector_graph_mapping(entities)
    logger.info("Mapping stats: %s", mapping_stats)
    return mapping_stats


def step6_validate(entities, relationships, records, logger):
    logger.info("=" * 60)
    logger.info("STEP 6: Validating graph")

    # Load mapping rows for check 12
    import csv
    mapping_rows = []
    if MAPPING_CSV.exists():
        with open(MAPPING_CSV, newline="", encoding="utf-8") as f:
            mapping_rows = list(csv.DictReader(f))

    val_result = validate_graph(entities, relationships, records, mapping_rows)
    logger.info("Validation passed: %s | Errors: %d | Warnings: %d",
                val_result["passed"], val_result["errors"], val_result["warnings"])
    return val_result


def step7_neo4j(logger):
    logger.info("=" * 60)
    logger.info("STEP 7: Generating Neo4j import scripts")
    generate_constraints()
    generate_import_script(NODES_CSV, RELATIONSHIPS_CSV)
    generate_neo4j_connection_script()
    logger.info("Neo4j scripts written to %s", GRAPH_DIR)


def step8_reports(entities, relationships, records, mapping_stats,
                  skipped_ents, skipped_rels, val_result, logger):
    logger.info("=" * 60)
    logger.info("STEP 8: Generating reports")
    ext_report = generate_extraction_report(
        entities, relationships, records,
        mapping_stats=mapping_stats,
        skipped_entities=skipped_ents,
        skipped_rels=skipped_rels,
    )
    generate_validation_report(val_result)
    logger.info("Reports saved to %s", GRAPH_DIR)
    return ext_report


# ─── README ───────────────────────────────────────────────────────────────────

def write_readme(ext_report: dict):
    content = f"""# Dataset B — Knowledge Graph Dataset
## GraphRAG-Based Home Appliance Diagnostic and Repair Assistance System

**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M')}

---

## 1. What Dataset B Contains

Dataset B is the Knowledge Graph layer of our GraphRAG system.
It is built from the validated MyFixit appliance repair dataset (Dataset A source).

| Metric | Value |
|--------|-------|
| Repair manuals | {ext_report['unique_manuals']} |
| Repair steps | {ext_report['repair_step_nodes']} |
| Total graph nodes | {ext_report['total_nodes']} |
| Total relationships | {ext_report['total_relationships']} |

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

> **Note:** Neo4j import has NOT been executed and verified as part of this pipeline.
> The import scripts are provided for the team to run when Neo4j is available.

---

## 7. Dataset A ↔ Dataset B Integration

`vector_graph_mapping.csv` links FAISS vector chunk IDs to graph RepairStep node IDs.

**Current status:** Dataset A (FAISS vector files) was not found in the project directory.
The mapping file is a template with all graph RepairStep node IDs pre-populated.
Once Dataset A is available, fill in the `chunk_id` column using `doc_id + step_id`.

The stable entity ID format for RepairStep nodes is:  `STEP_{{doc_id}}_{{step_id}}`

---

## 8. Current Limitations

1. **Dataset A mapping:** Template only — requires Dataset A chunk IDs to complete.
2. **NER not used:** Parts, Components, Problems extracted by keyword patterns. Some false positives and missed entities are expected.
3. **LLM extraction not used:** Complex entity coreference (e.g., "it", "the unit") is not resolved.
4. **Neo4j import pending:** Scripts are ready but import execution requires the team to set up Neo4j.
5. **Confidence scores:** Keyword-based extractions have confidence=0.70. Manual review recommended before treating as ground truth.

---

## 9. Manual Verification Requirements

- Part and Component entities with confidence < 0.85 should be spot-checked.
- Problem entities (keyword-based) may contain false positives.
- 1 title-based duplicate manual group was flagged during preprocessing.
- Cross-guide step_id reuse (816 step IDs) is expected MyFixit behaviour, not an error.
"""
    GRAPH_README.parent.mkdir(parents=True, exist_ok=True)
    with open(GRAPH_README, "w", encoding="utf-8") as f:
        f.write(content)


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    setup_logging()
    logger = logging.getLogger("run_graph_extraction")
    start = datetime.now()
    logger.info("Dataset B — Knowledge Graph extraction started at %s", start.isoformat())

    records                       = step1_load(logger)
    entities, skipped_ents        = step2_extract_entities(records, logger)
    relationships, skipped_rels   = step3_extract_relationships(records, entities, logger)
    n_nodes, n_rels               = step4_export(entities, relationships, logger)
    mapping_stats                 = step5_mapping(entities, logger)
    val_result                    = step6_validate(entities, relationships, records, logger)
    step7_neo4j(logger)
    ext_report = step8_reports(
        entities, relationships, records, mapping_stats,
        skipped_ents, skipped_rels, val_result, logger
    )
    write_readme(ext_report)

    duration = (datetime.now() - start).total_seconds()
    logger.info("=" * 60)
    logger.info("PIPELINE COMPLETE  (%.1f s)", duration)
    logger.info("  Total nodes        : %d", n_nodes)
    logger.info("  Total relationships: %d", n_rels)
    logger.info("  Validation passed  : %s", val_result["passed"])
    logger.info("=" * 60)
    logger.info("Output directory: %s", GRAPH_DIR)
    for f in sorted(GRAPH_DIR.iterdir()):
        if f.is_file():
            logger.info("  ✓  %s  (%d KB)", f.name, f.stat().st_size // 1024)

    print("\n✅  Dataset B — Knowledge Graph extraction complete.")
    print(f"   Nodes        : {n_nodes}")
    print(f"   Relationships: {n_rels}")
    print(f"   Validation   : {'PASSED' if val_result['passed'] else 'FAILED'}")
    print(f"   Output dir   : {GRAPH_DIR}")


if __name__ == "__main__":
    main()

