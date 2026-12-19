"""
export_graph.py
---------------
Export the extracted entities and relationships to all required output formats:
  - nodes.csv
  - relationships.csv
  - entities.json
  - relations.json
  - vector_graph_mapping.csv  (Dataset A ↔ Dataset B mapping)
"""

import csv
import json
import logging
import os
from pathlib import Path
from typing import Dict, List, Any

import pandas as pd

from graph_config import (
    NODES_CSV, RELATIONSHIPS_CSV, ENTITIES_JSON, RELATIONS_JSON,
    MAPPING_CSV
)
from entity_ids import step_id as _sid

logger = logging.getLogger(__name__)


def _safe(v: Any) -> str:
    """Convert any value to a CSV-safe string."""
    if v is None:
        return ""
    if isinstance(v, list):
        return "; ".join(str(x) for x in v)
    if isinstance(v, bool):
        return str(v).upper()
    return str(v)


def _serialise(obj: Any) -> Any:
    """Make objects JSON-serialisable."""
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    if isinstance(obj, list):
        return [_serialise(i) for i in obj]
    if isinstance(obj, dict):
        return {k: _serialise(v) for k, v in obj.items()}
    return str(obj)


# ─── Flatten entity dicts to a uniform node row ──────────────────────────────

def _entity_to_node_row(e: Dict) -> Dict:
    return {
        "entity_id":        _safe(e.get("entity_id")),
        "entity_name":      _safe(e.get("entity_name")),
        "entity_type":      _safe(e.get("entity_type")),
        "normalized_name":  _safe(e.get("normalized_name")),
        "doc_id":           _safe(e.get("doc_id")),
        "step_id":          _safe(e.get("step_id")),
        "url":              _safe(e.get("url")),
        "source_text":      _safe(e.get("source_text", ""))[:300],
        "extraction_method": _safe(e.get("extraction_method")),
        "confidence":       _safe(e.get("confidence")),
        "occurrence_count": _safe(e.get("occurrence_count", "")),
        "extra_props":      _safe({
            k: v for k, v in e.items()
            if k not in {"entity_id", "entity_name", "entity_type", "normalized_name",
                         "doc_id", "step_id", "url", "source_text",
                         "extraction_method", "confidence", "occurrence_count",
                         "occurrences"}
        }),
    }


NODE_FIELDS = [
    "entity_id", "entity_name", "entity_type", "normalized_name",
    "doc_id", "step_id", "url", "source_text",
    "extraction_method", "confidence", "occurrence_count", "extra_props",
]

REL_FIELDS = [
    "relationship_id", "source_entity_id", "relationship_type",
    "target_entity_id", "doc_id", "step_id",
    "evidence", "extraction_method", "confidence",
]


def export_nodes_csv(entities: Dict, out_path: Path = NODES_CSV) -> int:
    """Write all entity nodes to nodes.csv. Returns row count."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for group in entities.values():
        if isinstance(group, dict):
            for e in group.values():
                if isinstance(e, dict) and "entity_id" in e:
                    rows.append(_entity_to_node_row(e))

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=NODE_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    logger.info("Wrote %d nodes to %s", len(rows), out_path)
    return len(rows)


def export_relationships_csv(relationships: List[Dict], out_path: Path = RELATIONSHIPS_CSV) -> int:
    """Write all relationships to relationships.csv. Returns row count."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=REL_FIELDS)
        writer.writeheader()
        for rel in relationships:
            row = {k: _safe(rel.get(k)) for k in REL_FIELDS}
            writer.writerow(row)

    logger.info("Wrote %d relationships to %s", len(relationships), out_path)
    return len(relationships)


def export_entities_json(entities: Dict, out_path: Path = ENTITIES_JSON) -> int:
    """Write all entities to entities.json. Returns total entity count."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    flat_list = []
    for group_name, group in entities.items():
        if isinstance(group, dict):
            for e in group.values():
                if isinstance(e, dict) and "entity_id" in e:
                    flat_list.append(_serialise(e))

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(flat_list, f, indent=2, ensure_ascii=False)

    logger.info("Wrote %d entities to %s", len(flat_list), out_path)
    return len(flat_list)


def export_relations_json(relationships: List[Dict], out_path: Path = RELATIONS_JSON) -> int:
    """Write all relationships to relations.json. Returns relationship count."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump([_serialise(r) for r in relationships], f, indent=2, ensure_ascii=False)

    logger.info("Wrote %d relationships to %s", len(relationships), out_path)
    return len(relationships)


def export_vector_graph_mapping(
    entities: Dict,
    dataset_a_path: Path = None,
    out_path: Path = MAPPING_CSV,
) -> Dict:
    """
    Create a mapping between Dataset A vector chunks and Dataset B graph nodes.

    Strategy:
    - If Dataset A CSV exists: attempt to match on doc_id + step_id.
    - If Dataset A is absent: generate a template mapping from graph RepairStep nodes.
    Returns a dict with mapping stats.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    repair_steps = entities.get("repair_steps", {})

    # Try to find Dataset A
    da_path = dataset_a_path
    if da_path is None or not Path(da_path).exists():
        # Search common locations
        project_root = out_path.parent.parent.parent
        candidates = [
            project_root / "data" / "vector_dataset" / "chunks.csv",
            project_root / "data" / "processed" / "chunks.csv",
            project_root / "chunks.csv",
        ]
        da_path = next((p for p in candidates if p.exists()), None)

    dataset_a_found = da_path is not None and Path(da_path).exists()
    mapped = 0
    unmapped = 0
    rows = []

    if dataset_a_found:
        logger.info("Dataset A found at %s — attempting mapping", da_path)
        try:
            da_df = pd.read_csv(da_path)
            # Try to match on doc_id + step_id columns
            id_cols = [c for c in da_df.columns if "chunk" in c.lower() or "id" in c.lower()]
            doc_col  = next((c for c in da_df.columns if "doc" in c.lower()), None)
            step_col = next((c for c in da_df.columns if "step" in c.lower()), None)

            for _, da_row in da_df.iterrows():
                chunk_id = da_row.get("chunk_id", da_row.get(id_cols[0] if id_cols else da_df.columns[0]))
                doc_id   = da_row.get(doc_col) if doc_col else None
                step_id  = da_row.get(step_col) if step_col else None

                if doc_id and step_id:
                    eid = f"STEP_{int(doc_id)}_{int(step_id)}"
                    if eid in repair_steps:
                        rows.append({
                            "chunk_id":  chunk_id,
                            "doc_id":    doc_id,
                            "step_id":   step_id,
                            "entity_id": eid,
                            "mapped":    True,
                            "note":      "",
                        })
                        mapped += 1
                    else:
                        rows.append({
                            "chunk_id":  chunk_id,
                            "doc_id":    doc_id,
                            "step_id":   step_id,
                            "entity_id": "",
                            "mapped":    False,
                            "note":      "No matching graph RepairStep node",
                        })
                        unmapped += 1
                else:
                    rows.append({
                        "chunk_id":  chunk_id,
                        "doc_id":    "",
                        "step_id":   "",
                        "entity_id": "",
                        "mapped":    False,
                        "note":      "Missing doc_id or step_id in Dataset A chunk",
                    })
                    unmapped += 1
        except Exception as e:
            logger.warning("Failed to parse Dataset A: %s", e)
            dataset_a_found = False

    if not dataset_a_found:
        logger.warning(
            "Dataset A not found. Generating template mapping from graph RepairStep nodes."
        )
        # Generate template: one row per graph step, chunk_id left blank for Dataset A team
        for eid, step_entity in repair_steps.items():
            rows.append({
                "chunk_id":  "",   # To be filled when Dataset A is available
                "doc_id":    step_entity.get("doc_id", ""),
                "step_id":   step_entity.get("step_id", ""),
                "entity_id": eid,
                "mapped":    False,
                "note":      "Dataset A not yet available; chunk_id to be filled",
            })
        unmapped = len(rows)

    # Write CSV
    fieldnames = ["chunk_id", "doc_id", "step_id", "entity_id", "mapped", "note"]
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    logger.info(
        "Vector-graph mapping: %d rows (%d mapped, %d unmapped) -> %s",
        len(rows), mapped, unmapped, out_path
    )
    return {
        "dataset_a_found": dataset_a_found,
        "total_rows": len(rows),
        "mapped": mapped,
        "unmapped": unmapped,
    }

