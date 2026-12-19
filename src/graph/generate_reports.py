"""
generate_reports.py
-------------------
Generate extraction_report.json and validation_report.json for Dataset B.
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any

from graph_config import EXTRACTION_REPORT, VALIDATION_REPORT, RELATIONSHIP_TYPES

logger = logging.getLogger(__name__)


def _safe_json(obj: Any) -> Any:
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    if isinstance(obj, list):
        return [_safe_json(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _safe_json(v) for k, v in obj.items()}
    return str(obj)


def generate_extraction_report(
    entities: Dict,
    relationships: List[Dict],
    records: List[Dict],
    dup_report: Dict = None,
    mapping_stats: Dict = None,
    skipped_entities: List = None,
    skipped_rels: List = None,
    out_path: Path = EXTRACTION_REPORT,
) -> Dict:
    """Generate and save the extraction report."""
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Node counts by type
    nodes_by_type = {
        group_name: len(group)
        for group_name, group in entities.items()
        if isinstance(group, dict) and group_name != "skipped"
    }
    total_nodes = sum(nodes_by_type.values())

    # Relationships by type
    from collections import Counter, defaultdict
    rel_by_type = Counter(r["relationship_type"] for r in relationships)

    # Isolated nodes: nodes with no relationships
    all_node_ids = set()
    for group in entities.values():
        if isinstance(group, dict):
            all_node_ids.update(k for k in group if isinstance(group.get(k), dict))

    connected_node_ids = set()
    for r in relationships:
        connected_node_ids.add(r.get("source_entity_id", ""))
        connected_node_ids.add(r.get("target_entity_id", ""))
    isolated_nodes = all_node_ids - connected_node_ids

    # Missing evidence count
    missing_evidence = sum(1 for r in relationships if not (r.get("evidence") or "").strip())

    # Entities needing manual verification (keyword-based, lower confidence)
    needs_verification = sum(
        1 for group in entities.values()
        if isinstance(group, dict)
        for e in group.values()
        if isinstance(e, dict) and e.get("confidence", 1.0) < 0.85
    )

    report = {
        "generated_at": datetime.now().isoformat(),
        "source_file": str(Path(records[0].get("url", "")) if records else ""),
        "manuals_processed": len(records),
        "unique_manuals": len(entities.get("manuals", {})),
        "repair_steps_processed": len(records),
        "repair_step_nodes": len(entities.get("repair_steps", {})),

        "nodes_by_entity_type": nodes_by_type,
        "total_nodes": total_nodes,

        "relationships_by_type": dict(rel_by_type),
        "total_relationships": len(relationships),

        "isolated_node_count": len(isolated_nodes),
        "isolated_node_ids_sample": list(isolated_nodes)[:10],

        "skipped_entity_records": len(skipped_entities or []),
        "skipped_relationship_records": len(skipped_rels or []),

        "relationships_missing_evidence": missing_evidence,
        "entities_requiring_verification": needs_verification,

        "vector_graph_mapping": mapping_stats or {},

        "extraction_notes": [
            "Manuals and RepairStep nodes: extracted from structured metadata (confidence=1.0)",
            "Categories and Appliances: extracted from category field and ancestors (confidence=1.0)",
            "Tools: extracted from tools_extracted field (confidence=1.0)",
            "RepairActions: extracted from candidate_actions, validated against text (confidence=0.85)",
            "Parts: keyword pattern matching against text_clean (confidence=0.70)",
            "Components: subject field (confidence=1.0) + keyword matching (confidence=0.70)",
            "Problems: keyword pattern matching against text_clean (confidence=0.70)",
            "Dataset A not found — vector_graph_mapping.csv is a template for future population",
        ],
    }

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(_safe_json(report), f, indent=2, ensure_ascii=False)

    logger.info("Written extraction report to %s", out_path)
    return report


def generate_validation_report(
    validation_result: Dict,
    out_path: Path = VALIDATION_REPORT,
) -> None:
    """Save the validation report JSON."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result = dict(validation_result)
    result["generated_at"] = datetime.now().isoformat()

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(_safe_json(result), f, indent=2, ensure_ascii=False)

    logger.info("Written validation report to %s", out_path)

