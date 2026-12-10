"""
neo4j_run_import.py
-------------------
Automated Neo4j import for Dataset B — Knowledge Graph.

This script:
  1. Verifies Neo4j is reachable on bolt://localhost:7687
  2. Creates all uniqueness constraints and indexes
  3. Imports all nodes (9 entity types) via LOAD CSV
  4. Imports all relationships (8 types) via LOAD CSV
  5. Verifies final node and relationship counts
  6. Saves an import summary to data/graph_dataset/neo4j_import_summary.json

Usage:
    export NEO4J_PASSWORD=yourpassword
    python data/graph_dataset/neo4j_run_import.py

Requirements:
    pip install neo4j

Credentials are read from environment variables — NEVER hardcoded.
"""

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# ─── Credentials from environment ────────────────────────────────────────────
NEO4J_URI      = os.environ.get("NEO4J_URI",      "bolt://localhost:7687")
NEO4J_USER     = os.environ.get("NEO4J_USER",     "neo4j")
NEO4J_PASSWORD = os.environ.get("NEO4J_PASSWORD", "")

GRAPH_DIR = Path(__file__).resolve().parent

# ─── Entity type → Cypher label map ──────────────────────────────────────────
ENTITY_LABEL = {
    "APPLIANCE":     "Appliance",
    "CATEGORY":      "Category",
    "COMPONENT":     "Component",
    "MANUAL":        "Manual",
    "PART":          "Part",
    "PROBLEM":       "Problem",
    "REPAIR_ACTION": "RepairAction",
    "REPAIR_STEP":   "RepairStep",
    "TOOL":          "Tool",
}

REL_ENDPOINT_LABELS = {
    "BELONGS_TO_CATEGORY": ("Manual", "Category"),
    "HAS_COMPONENT":       ("Manual", "Component"),
    "HAS_PROBLEM":         ("Manual", "Problem"),
    "HAS_STEP":            ("Manual", "RepairStep"),
    "NEXT_STEP":           ("RepairStep", "RepairStep"),
    "REPAIRED_BY":         ("RepairStep", "RepairAction"),
    "REQUIRES_TOOL":       ("RepairStep", "Tool"),
    "USES_PART":           ("RepairStep", "Part"),
}

RELATIONSHIP_TYPES = list(REL_ENDPOINT_LABELS.keys())

# ─── Node SET clause (shared for all types) ───────────────────────────────────
NODE_SET = """\
SET n.entity_name       = row.entity_name,
    n.normalized_name   = row.normalized_name,
    n.doc_id            = toIntegerOrNull(row.doc_id),
    n.step_id           = toIntegerOrNull(row.step_id),
    n.url               = row.url,
    n.source_text       = row.source_text,
    n.extraction_method = row.extraction_method,
    n.confidence        = toFloatOrNull(row.confidence),
    n.occurrence_count  = toIntegerOrNull(row.occurrence_count)"""


def check_dependencies():
    try:
        from neo4j import GraphDatabase
        return GraphDatabase
    except ImportError:
        print("ERROR: neo4j driver not installed.")
        print("       Run: pip install neo4j")
        sys.exit(1)


def get_driver(GraphDatabase):
    if not NEO4J_PASSWORD:
        print("ERROR: NEO4J_PASSWORD environment variable is not set.")
        print("       Run: export NEO4J_PASSWORD=yourpassword")
        sys.exit(1)
    return GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))


def wait_for_neo4j(driver, max_wait=30):
    """Poll until Neo4j is ready, up to max_wait seconds."""
    print(f"Connecting to Neo4j at {NEO4J_URI} ...", end="", flush=True)
    for i in range(max_wait):
        try:
            with driver.session() as s:
                s.run("RETURN 1").single()
            print(" connected.")
            return True
        except Exception:
            print(".", end="", flush=True)
            time.sleep(1)
    print("\nFAILED: Could not connect after", max_wait, "seconds.")
    return False


def run_query(driver, query: str, description: str = "") -> int:
    """Run a Cypher write query and return the count of nodes/rels affected."""
    with driver.session() as s:
        result = s.run(query)
        summary = result.consume()
        counters = summary.counters
        total = (counters.nodes_created + counters.relationships_created +
                 counters.constraints_added + counters.indexes_added)
        if description:
            print(f"  {description}: +{total}")
        return total


def create_constraints(driver):
    """Step 1: Create uniqueness constraints and indexes."""
    print("\n── Step 1: Creating constraints and indexes ──")

    for etype, label in sorted(ENTITY_LABEL.items()):
        q = (
            f"CREATE CONSTRAINT {label.lower()}_entity_id IF NOT EXISTS "
            f"FOR (n:{label}) REQUIRE n.entity_id IS UNIQUE"
        )
        run_query(driver, q, f"Constraint: {label}.entity_id")

    # Indexes
    for etype, label in sorted(ENTITY_LABEL.items()):
        q = (
            f"CREATE INDEX {label.lower()}_norm_name IF NOT EXISTS "
            f"FOR (n:{label}) ON (n.normalized_name)"
        )
        run_query(driver, q, f"Index: {label}.normalized_name")

    run_query(driver,
              "CREATE INDEX repair_step_doc_id IF NOT EXISTS FOR (n:RepairStep) ON (n.doc_id)",
              "Index: RepairStep.doc_id")
    run_query(driver,
              "CREATE INDEX repair_step_order IF NOT EXISTS FOR (n:RepairStep) ON (n.order)",
              "Index: RepairStep.order")


def import_nodes(driver) -> dict:
    """Step 2: Import all node types via LOAD CSV."""
    print("\n── Step 2: Importing nodes ──")
    counts = {}
    for etype, label in sorted(ENTITY_LABEL.items()):
        q = f"""
LOAD CSV WITH HEADERS FROM 'file:///nodes.csv' AS row
WITH row WHERE row.entity_type = '{etype}'
MERGE (n:{label} {{entity_id: row.entity_id}})
{NODE_SET}
"""
        with driver.session() as s:
            result = s.run(q)
            summary = result.consume()
            c = summary.counters.nodes_created
            counts[label] = c
            print(f"  {label:<20}: {c} nodes created")
    return counts


def import_relationships(driver) -> dict:
    """Step 3: Import all relationship types via LOAD CSV."""
    print("\n── Step 3: Importing relationships ──")
    counts = {}
    for rtype in RELATIONSHIP_TYPES:
        src_label, tgt_label = REL_ENDPOINT_LABELS[rtype]
        q = f"""
LOAD CSV WITH HEADERS FROM 'file:///relationships.csv' AS row
WITH row WHERE row.relationship_type = '{rtype}'
MATCH (src:{src_label} {{entity_id: row.source_entity_id}})
MATCH (tgt:{tgt_label} {{entity_id: row.target_entity_id}})
MERGE (src)-[r:{rtype} {{relationship_id: row.relationship_id}}]->(tgt)
SET r.doc_id            = toIntegerOrNull(row.doc_id),
    r.step_id           = toIntegerOrNull(row.step_id),
    r.evidence          = row.evidence,
    r.extraction_method = row.extraction_method,
    r.confidence        = toFloatOrNull(row.confidence)
"""
        with driver.session() as s:
            result = s.run(q)
            summary = result.consume()
            c = summary.counters.relationships_created
            counts[rtype] = c
            print(f"  {rtype:<30}: {c} relationships created")
    return counts


def verify_counts(driver) -> dict:
    """Step 4: Verify final node and relationship counts in the DB."""
    print("\n── Step 4: Verifying graph counts ──")

    with driver.session() as s:
        node_result = s.run(
            "MATCH (n) RETURN labels(n)[0] AS label, count(n) AS count ORDER BY count DESC"
        )
        node_counts = {r["label"]: r["count"] for r in node_result}

        rel_result = s.run(
            "MATCH ()-[r]->() RETURN type(r) AS rel_type, count(r) AS count ORDER BY count DESC"
        )
        rel_counts = {r["rel_type"]: r["count"] for r in rel_result}

    print("  Nodes:")
    for label, count in sorted(node_counts.items(), key=lambda x: -x[1]):
        print(f"    {label:<20}: {count}")
    print(f"    {'TOTAL':<20}: {sum(node_counts.values())}")

    print("  Relationships:")
    for rtype, count in sorted(rel_counts.items(), key=lambda x: -x[1]):
        print(f"    {rtype:<30}: {count}")
    print(f"    {'TOTAL':<30}: {sum(rel_counts.values())}")

    return {"nodes": node_counts, "relationships": rel_counts}


def save_summary(node_counts_imported, rel_counts_imported, db_counts):
    summary = {
        "generated_at": datetime.now().isoformat(),
        "neo4j_uri": NEO4J_URI,
        "nodes_imported": node_counts_imported,
        "relationships_imported": rel_counts_imported,
        "database_counts": db_counts,
        "total_nodes_in_db": sum(db_counts.get("nodes", {}).values()),
        "total_relationships_in_db": sum(db_counts.get("relationships", {}).values()),
        "status": "SUCCESS",
    }
    out_path = GRAPH_DIR / "neo4j_import_summary.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"\n  Import summary saved to: {out_path}")


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("Neo4j Import — GraphRAG Home Appliance Project")
    print("=" * 60)

    GraphDatabase = check_dependencies()
    driver = get_driver(GraphDatabase)

    if not wait_for_neo4j(driver):
        print("\nMake sure your Neo4j DBMS is started in Neo4j Desktop.")
        sys.exit(1)

    try:
        create_constraints(driver)
        node_counts   = import_nodes(driver)
        rel_counts    = import_relationships(driver)
        db_counts     = verify_counts(driver)
        save_summary(node_counts, rel_counts, db_counts)

        total_nodes = sum(db_counts.get("nodes", {}).values())
        total_rels  = sum(db_counts.get("relationships", {}).values())

        print("\n" + "=" * 60)
        print("✅  Import complete!")
        print(f"   Total nodes        : {total_nodes}")
        print(f"   Total relationships: {total_rels}")
        print("=" * 60)

    finally:
        driver.close()


if __name__ == "__main__":
    main()

