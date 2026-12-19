"""
neo4j_export.py
---------------
Generate Neo4j Cypher import scripts from the graph dataset.

Produces:
  - neo4j_constraints.cypher   : uniqueness constraints for each entity type
  - neo4j_import.cypher        : LOAD CSV import statements

Also provides a Python Neo4j connection helper (requires neo4j driver + env vars).
Does NOT hardcode credentials.
"""

import logging
from pathlib import Path
from typing import Dict, List

from graph_config import (
    GRAPH_DIR, NEO4J_CONSTRAINTS, NEO4J_IMPORT, ENTITY_TYPES
)

logger = logging.getLogger(__name__)

# Neo4j label mapping (entity_type -> Cypher node label)
NEO4J_LABEL = {
    "MANUAL":        "Manual",
    "REPAIR_STEP":   "RepairStep",
    "APPLIANCE":     "Appliance",
    "CATEGORY":      "Category",
    "TOOL":          "Tool",
    "PART":          "Part",
    "REPAIR_ACTION": "RepairAction",
    "PROBLEM":       "Problem",
    "COMPONENT":     "Component",
}

# Relationship type -> Cypher relationship type
NEO4J_REL_TYPE = {
    "HAS_STEP":           "HAS_STEP",
    "NEXT_STEP":          "NEXT_STEP",
    "REQUIRES_TOOL":      "REQUIRES_TOOL",
    "REPAIRED_BY":        "REPAIRED_BY",
    "USES_PART":          "USES_PART",
    "HAS_COMPONENT":      "HAS_COMPONENT",
    "HAS_PROBLEM":        "HAS_PROBLEM",
    "BELONGS_TO_CATEGORY": "BELONGS_TO_CATEGORY",
    "PART_OF_MANUAL":     "PART_OF_MANUAL",
}


# Relationship type -> (source_label, target_label)
REL_ENDPOINT_LABELS = {
    "BELONGS_TO_CATEGORY": ("Manual", "Category"),
    "HAS_COMPONENT":       ("Manual", "Component"),
    "HAS_PROBLEM":         ("Manual", "Problem"),
    "HAS_STEP":            ("Manual", "RepairStep"),
    "NEXT_STEP":           ("RepairStep", "RepairStep"),
    "REPAIRED_BY":         ("RepairStep", "RepairAction"),
    "REQUIRES_TOOL":       ("RepairStep", "Tool"),
    "USES_PART":           ("RepairStep", "Part"),
    "PART_OF_MANUAL":      ("RepairStep", "Manual"),
}


def generate_constraints(out_path: Path = NEO4J_CONSTRAINTS) -> None:
    """Write Neo4j uniqueness constraint Cypher statements."""
    out_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "// ============================================================",
        "// Neo4j Uniqueness Constraints — GraphRAG Home Appliance Project",
        "// Compatible with Neo4j 4.x and 5.x",
        "// Run this script BEFORE importing nodes and relationships.",
        "// ============================================================",
        "",
        "// Drop existing constraints first (safe to run on empty DB)",
    ]

    for etype in sorted(ENTITY_TYPES):
        label = NEO4J_LABEL.get(etype, etype)
        lines.append(
            f"CREATE CONSTRAINT {label.lower()}_entity_id IF NOT EXISTS "
            f"FOR (n:{label}) REQUIRE n.entity_id IS UNIQUE;"
        )

    lines += [
        "",
        "// Optional: index on normalized_name for faster lookups",
    ]
    for etype in sorted(ENTITY_TYPES):
        label = NEO4J_LABEL.get(etype, etype)
        lines.append(
            f"CREATE INDEX {label.lower()}_norm_name IF NOT EXISTS "
            f"FOR (n:{label}) ON (n.normalized_name);"
        )

    lines += ["", "// Index on doc_id for step traversal",
              "CREATE INDEX repair_step_doc_id IF NOT EXISTS FOR (n:RepairStep) ON (n.doc_id);",
              "CREATE INDEX repair_step_order IF NOT EXISTS FOR (n:RepairStep) ON (n.order);",
              ""]

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    logger.info("Written Neo4j constraints to %s", out_path)


def generate_import_script(
    nodes_csv_path: Path,
    rels_csv_path: Path,
    out_path: Path = NEO4J_IMPORT,
    neo4j_import_dir: str = "/var/lib/neo4j/import",
) -> None:
    """
    Write Neo4j LOAD CSV import Cypher statements.

    Parameters
    ----------
    nodes_csv_path   : absolute path to nodes.csv
    rels_csv_path    : absolute path to relationships.csv
    out_path         : output .cypher file path
    neo4j_import_dir : the Neo4j server's configured import directory.
                       Copy nodes.csv and relationships.csv there before running.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)

    nodes_filename = nodes_csv_path.name
    rels_filename  = rels_csv_path.name

    lines = [
        "// ============================================================",
        "// Neo4j LOAD CSV Import Script — GraphRAG Home Appliance Project",
        "// ============================================================",
        "//",
        "// BEFORE RUNNING:",
        f"// 1. Copy nodes.csv      -> {neo4j_import_dir}/{nodes_filename}",
        f"// 2. Copy relationships.csv -> {neo4j_import_dir}/{rels_filename}",
        "// 3. Run neo4j_constraints.cypher first.",
        "// 4. Then run this script in Neo4j Browser or cypher-shell.",
        "//",
        "// Neo4j version: 4.x / 5.x (LOAD CSV syntax is compatible with both)",
        "// ============================================================",
        "",
        "// ── STEP 1: Import nodes ──────────────────────────────────────────────",
        "",
    ]

    # Import one MERGE per entity type
    for etype in sorted(ENTITY_TYPES):
        label = NEO4J_LABEL.get(etype, etype)
        lines += [
            f"// Import {label} nodes",
            f"LOAD CSV WITH HEADERS FROM 'file:///{nodes_filename}' AS row",
            f"WITH row WHERE row.entity_type = '{etype}'",
            f"MERGE (n:{label} {{entity_id: row.entity_id}})",
            f"SET n.entity_name      = row.entity_name,",
            f"    n.normalized_name  = row.normalized_name,",
            f"    n.doc_id           = toIntegerOrNull(row.doc_id),",
            f"    n.step_id          = toIntegerOrNull(row.step_id),",
            f"    n.url              = row.url,",
            f"    n.source_text      = row.source_text,",
            f"    n.extraction_method = row.extraction_method,",
            f"    n.confidence       = toFloatOrNull(row.confidence),",
            f"    n.occurrence_count = toIntegerOrNull(row.occurrence_count);",
            "",
        ]

    lines += [
        "// ── STEP 2: Import relationships ─────────────────────────────────────",
        "",
    ]

    # Import relationships — one pass per relationship type to allow label-specific MATCH
    for rtype in sorted(NEO4J_REL_TYPE.keys()):
        cypher_type = NEO4J_REL_TYPE[rtype]
        src_label, tgt_label = REL_ENDPOINT_LABELS[rtype]
        lines += [
            f"// Import {cypher_type} relationships ({src_label} -> {tgt_label})",
            f"LOAD CSV WITH HEADERS FROM 'file:///{rels_filename}' AS row",
            f"WITH row WHERE row.relationship_type = '{rtype}'",
            f"MATCH (src:{src_label} {{entity_id: row.source_entity_id}})",
            f"MATCH (tgt:{tgt_label} {{entity_id: row.target_entity_id}})",
            f"MERGE (src)-[r:{cypher_type} {{relationship_id: row.relationship_id}}]->(tgt)",
            f"SET r.doc_id            = toIntegerOrNull(row.doc_id),",
            f"    r.step_id           = toIntegerOrNull(row.step_id),",
            f"    r.evidence          = row.evidence,",
            f"    r.extraction_method = row.extraction_method,",
            f"    r.confidence        = toFloatOrNull(row.confidence);",
            "",
        ]

    lines += [
        "// ── STEP 3: Verify ───────────────────────────────────────────────────",
        "MATCH (n) RETURN labels(n)[0] AS label, count(n) AS count ORDER BY count DESC;",
        "MATCH ()-[r]->() RETURN type(r) AS rel_type, count(r) AS count ORDER BY count DESC;",
        "",
    ]

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    logger.info("Written Neo4j import script to %s", out_path)


def generate_neo4j_connection_script(out_path: Path = None) -> None:
    """
    Write a Python Neo4j connection helper script.
    Credentials are read from environment variables — never hardcoded.
    """
    if out_path is None:
        out_path = GRAPH_DIR / "neo4j_connect.py"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    script = '''\
"""
neo4j_connect.py
----------------
Neo4j connection helper for the GraphRAG Home Appliance project.

Credentials are read from environment variables:
  NEO4J_URI      e.g. bolt://localhost:7687
  NEO4J_USER     e.g. neo4j
  NEO4J_PASSWORD e.g. your_password_here

Usage:
    export NEO4J_URI=bolt://localhost:7687
    export NEO4J_USER=neo4j
    export NEO4J_PASSWORD=yourpassword
    python data/graph_dataset/neo4j_connect.py
"""

import os
import sys

try:
    from neo4j import GraphDatabase
except ImportError:
    print("ERROR: neo4j driver not installed. Run: pip install neo4j")
    sys.exit(1)

NEO4J_URI      = os.environ.get("NEO4J_URI",      "bolt://localhost:7687")
NEO4J_USER     = os.environ.get("NEO4J_USER",     "neo4j")
NEO4J_PASSWORD = os.environ.get("NEO4J_PASSWORD", "")

if not NEO4J_PASSWORD:
    print("ERROR: NEO4J_PASSWORD environment variable is not set.")
    sys.exit(1)


def get_driver():
    return GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))


def verify_connection():
    driver = get_driver()
    try:
        with driver.session() as session:
            result = session.run("RETURN 1 AS ok")
            record = result.single()
            if record and record["ok"] == 1:
                print(f"Connected to Neo4j at {NEO4J_URI}")
                return True
    except Exception as e:
        print(f"Connection failed: {e}")
        return False
    finally:
        driver.close()


def count_nodes():
    driver = get_driver()
    try:
        with driver.session() as session:
            result = session.run(
                "MATCH (n) RETURN labels(n)[0] AS label, count(n) AS count ORDER BY count DESC"
            )
            print("Node counts:")
            for record in result:
                print(f"  {record['label']}: {record['count']}")
    finally:
        driver.close()


def count_relationships():
    driver = get_driver()
    try:
        with driver.session() as session:
            result = session.run(
                "MATCH ()-[r]->() RETURN type(r) AS rel_type, count(r) AS count ORDER BY count DESC"
            )
            print("Relationship counts:")
            for record in result:
                print(f"  {record['rel_type']}: {record['count']}")
    finally:
        driver.close()


if __name__ == "__main__":
    if verify_connection():
        count_nodes()
        count_relationships()
'''
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(script)
    logger.info("Written Neo4j connection script to %s", out_path)

