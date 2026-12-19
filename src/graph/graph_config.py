"""
graph_config.py
---------------
Central configuration for the Knowledge Graph extraction pipeline.
All paths, constants, and entity/relationship type definitions live here.
"""

from pathlib import Path

# ─── Project paths ────────────────────────────────────────────────────────────
PROJECT_ROOT   = Path(__file__).resolve().parent.parent.parent
DATA_DIR       = PROJECT_ROOT / "data"
PROCESSED_DIR  = DATA_DIR / "processed"
GRAPH_DIR      = DATA_DIR / "graph_dataset"
REPORTS_DIR    = DATA_DIR / "reports"

# Primary input
VALIDATED_JSON = PROCESSED_DIR / "appliance_repair_steps_validated.json"

# Graph outputs
NODES_CSV          = GRAPH_DIR / "nodes.csv"
RELATIONSHIPS_CSV  = GRAPH_DIR / "relationships.csv"
ENTITIES_JSON      = GRAPH_DIR / "entities.json"
RELATIONS_JSON     = GRAPH_DIR / "relations.json"
MAPPING_CSV        = GRAPH_DIR / "vector_graph_mapping.csv"
EXTRACTION_REPORT  = GRAPH_DIR / "extraction_report.json"
VALIDATION_REPORT  = GRAPH_DIR / "validation_report.json"
NEO4J_CONSTRAINTS  = GRAPH_DIR / "neo4j_constraints.cypher"
NEO4J_IMPORT       = GRAPH_DIR / "neo4j_import.cypher"
GRAPH_README       = GRAPH_DIR / "README.md"
GRAPH_LOG          = GRAPH_DIR / "graph_extraction.log"

# ─── Entity types ─────────────────────────────────────────────────────────────
ENTITY_TYPES = {
    "MANUAL",
    "REPAIR_STEP",
    "APPLIANCE",
    "CATEGORY",
    "TOOL",
    "PART",
    "REPAIR_ACTION",
    "PROBLEM",
    "COMPONENT",
}

# ─── Relationship types ───────────────────────────────────────────────────────
RELATIONSHIP_TYPES = {
    "HAS_STEP",
    "NEXT_STEP",
    "REQUIRES_TOOL",
    "REPAIRED_BY",
    "USES_PART",
    "HAS_COMPONENT",
    "HAS_PROBLEM",
    "BELONGS_TO_CATEGORY",
    "PART_OF_MANUAL",
}

# ─── Entity ID prefixes ───────────────────────────────────────────────────────
# Stable, human-readable prefix for each entity type
ID_PREFIXES = {
    "MANUAL":        "MAN",
    "REPAIR_STEP":   "STEP",
    "APPLIANCE":     "APP",
    "CATEGORY":      "CAT",
    "TOOL":          "TOOL",
    "PART":          "PART",
    "REPAIR_ACTION": "ACT",
    "PROBLEM":       "PROB",
    "COMPONENT":     "COMP",
}

# ─── Extraction config ────────────────────────────────────────────────────────
# Minimum non-whitespace characters for a valid entity name
MIN_ENTITY_NAME_LEN = 2

# How confident we are in structured-metadata extractions (1.0 = certain)
CONFIDENCE_STRUCTURED  = 1.0
CONFIDENCE_RULE_BASED  = 0.85
CONFIDENCE_KEYWORD     = 0.70

