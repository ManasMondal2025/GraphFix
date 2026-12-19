"""
extract_relationships.py
------------------------
Rule-based relationship extraction for the Knowledge Graph.

Relationship types:
  HAS_STEP             Manual → RepairStep
  NEXT_STEP            RepairStep → RepairStep  (consecutive within same manual)
  REQUIRES_TOOL        RepairStep → Tool
  REPAIRED_BY          RepairStep → RepairAction
  USES_PART            RepairStep → Part
  HAS_COMPONENT        (Appliance or Manual) → Component
  HAS_PROBLEM          Manual → Problem  (when problem mentioned in title/text)
  BELONGS_TO_CATEGORY  Manual → Category

Rules enforced:
  - Every relationship must have supporting evidence text.
  - NEXT_STEP only connects consecutive steps within the same manual.
  - tool relationships use tools_extracted (step-level), not toolbox.
  - Relationships are not auto-created from co-occurrence alone.
  - Duplicate relationships are detected and deduplicated.
"""

import logging
from collections import defaultdict
from typing import Dict, List

from entity_ids import (
    manual_id, step_id as make_step_id, tool_id, category_id,
    action_id, part_id, component_id, problem_id, appliance_id,
    relationship_id
)
from graph_config import CONFIDENCE_STRUCTURED, CONFIDENCE_RULE_BASED, CONFIDENCE_KEYWORD
from extract_entities import normalize_name, PART_KEYWORDS, PROBLEM_KEYWORDS

logger = logging.getLogger(__name__)


def extract_all_relationships(
    records: List[Dict],
    entities: Dict,
) -> Dict:
    """
    Extract all relationships from the validated step records.

    Parameters
    ----------
    records  : list of validated step dicts
    entities : output of extract_all_entities()

    Returns
    -------
    dict with:
        'relationships' : list of relationship dicts
        'skipped'       : list of skipped/invalid relationships
    """
    relationships: List[Dict] = []
    seen_rel_ids: set = set()
    skipped: List[Dict] = []

    # Pre-build a {doc_id: [sorted steps by order]} index
    manual_steps: Dict[int, List[Dict]] = defaultdict(list)
    for rec in records:
        doc_id = rec.get("doc_id")
        if doc_id is not None:
            manual_steps[doc_id].append(rec)
    # Sort each manual's steps by order
    for doc_id in manual_steps:
        manual_steps[doc_id].sort(key=lambda r: r.get("order", 0))

    def _add_rel(src_id, rel_type, tgt_id, doc_id, step_id_val, evidence, method, conf):
        """Add a relationship if both endpoints exist and it is not a duplicate."""
        # Both endpoints must exist in the node set
        all_nodes = {
            **entities["manuals"], **entities["repair_steps"],
            **entities["categories"], **entities["appliances"],
            **entities["tools"], **entities["repair_actions"],
            **entities["parts"], **entities["components"],
            **entities["problems"],
        }
        if src_id not in all_nodes:
            skipped.append({"reason": f"source not in nodes: {src_id}", "rel_type": rel_type})
            return
        if tgt_id not in all_nodes:
            skipped.append({"reason": f"target not in nodes: {tgt_id}", "rel_type": rel_type})
            return

        rid = relationship_id(src_id, rel_type, tgt_id)
        if rid in seen_rel_ids:
            return   # duplicate, skip silently
        seen_rel_ids.add(rid)

        relationships.append({
            "relationship_id":  rid,
            "source_entity_id": src_id,
            "relationship_type": rel_type,
            "target_entity_id": tgt_id,
            "doc_id":           doc_id,
            "step_id":          step_id_val,
            "evidence":         evidence[:500] if evidence else "",
            "extraction_method": method,
            "confidence":       conf,
        })

    # ─── Pass 1: Per-record relationships ────────────────────────────────────
    for rec in records:
        doc_id      = rec.get("doc_id")
        step_id_val = rec.get("step_id")
        order       = rec.get("order", 0)
        title       = (rec.get("title") or "").strip()
        category    = (rec.get("category") or "").strip()
        subject     = (rec.get("subject") or "").strip()
        text        = (rec.get("text_clean") or "").strip()
        ancestors   = rec.get("ancestors") or []
        tools_ext   = rec.get("tools_extracted") or []
        actions     = rec.get("candidate_actions") or []
        url         = rec.get("url") or ""

        if doc_id is None or step_id_val is None:
            continue

        mid = manual_id(doc_id)
        sid = make_step_id(doc_id, step_id_val)

        # 1. Manual HAS_STEP RepairStep
        _add_rel(
            mid, "HAS_STEP", sid,
            doc_id, step_id_val,
            f"Manual '{title}' contains step {step_id_val} (order {order})",
            "structured_metadata", CONFIDENCE_STRUCTURED,
        )

        # 2. RepairStep BELONGS_TO_CATEGORY Category (via manual's category)
        if category:
            _add_rel(
                mid, "BELONGS_TO_CATEGORY", category_id(category),
                doc_id, None,
                f"Manual category: {category}",
                "structured_metadata", CONFIDENCE_STRUCTURED,
            )
        # Ancestor categories
        for anc in ancestors:
            if anc.strip().lower() not in {"root", "appliance"}:
                _add_rel(
                    mid, "BELONGS_TO_CATEGORY", category_id(anc),
                    doc_id, None,
                    f"Manual ancestor category: {anc}",
                    "structured_metadata", CONFIDENCE_STRUCTURED,
                )

        # 3. RepairStep REQUIRES_TOOL Tool (step-level tools_extracted only)
        import re
        for tool_name in tools_ext:
            if isinstance(tool_name, str) and tool_name.strip():
                tid = tool_id(tool_name)
                if tid in entities["tools"]:
                    _add_rel(
                        sid, "REQUIRES_TOOL", tid,
                        doc_id, step_id_val,
                        f"Tool '{tool_name}' extracted for step {step_id_val}. Text: {text[:200]}",
                        "structured_field_tools_extracted", CONFIDENCE_STRUCTURED,
                    )

        # 4. RepairStep REPAIRED_BY RepairAction
        for action_verb in actions:
            if isinstance(action_verb, str):
                import re as _re
                if _re.search(r"\b" + _re.escape(action_verb) + r"\b", text, _re.IGNORECASE):
                    act_id = action_id(action_verb)
                    if act_id in entities["repair_actions"]:
                        _add_rel(
                            sid, "REPAIRED_BY", act_id,
                            doc_id, step_id_val,
                            f"Action '{action_verb}' found in step text: {text[:200]}",
                            "candidate_actions_validated", CONFIDENCE_RULE_BASED,
                        )

        # 5. RepairStep USES_PART Part (keyword match in text)
        for m in PART_KEYWORDS.finditer(text):
            pname = m.group(0).strip()
            pid_val = part_id(pname)
            if pid_val in entities["parts"]:
                evidence = text[max(0, m.start()-40):m.end()+40].strip()
                _add_rel(
                    sid, "USES_PART", pid_val,
                    doc_id, step_id_val,
                    f"Part '{pname}' mentioned in step text: {evidence}",
                    "keyword_pattern_part", CONFIDENCE_KEYWORD,
                )

        # 6. Manual HAS_COMPONENT Component (via subject field)
        if subject:
            cmp_id = component_id(subject)
            if cmp_id in entities["components"]:
                _add_rel(
                    mid, "HAS_COMPONENT", cmp_id,
                    doc_id, step_id_val,
                    f"Subject field: '{subject}'",
                    "structured_field_subject", CONFIDENCE_STRUCTURED,
                )

        # 7. Manual HAS_PROBLEM Problem (keyword match in step text)
        for m in PROBLEM_KEYWORDS.finditer(text):
            prob_text = m.group(0).strip()
            prob_id_val = problem_id(prob_text)
            if prob_id_val in entities["problems"]:
                evidence = text[max(0, m.start()-40):m.end()+40].strip()
                _add_rel(
                    mid, "HAS_PROBLEM", prob_id_val,
                    doc_id, step_id_val,
                    f"Problem '{prob_text}' mentioned in step {step_id_val}: {evidence}",
                    "keyword_pattern_problem", CONFIDENCE_KEYWORD,
                )

    # ─── Pass 2: NEXT_STEP relationships ─────────────────────────────────────
    for doc_id, steps in manual_steps.items():
        for i in range(len(steps) - 1):
            curr = steps[i]
            nxt  = steps[i + 1]
            curr_sid = make_step_id(doc_id, curr["step_id"])
            next_sid = make_step_id(doc_id, nxt["step_id"])

            # Verify consecutive by order
            if nxt.get("order", 0) == curr.get("order", 0) + 1 or \
               nxt.get("order", 0) > curr.get("order", 0):
                _add_rel(
                    curr_sid, "NEXT_STEP", next_sid,
                    doc_id, curr["step_id"],
                    f"Step {curr['order']} → Step {nxt['order']} in manual {doc_id}",
                    "structured_ordering", CONFIDENCE_STRUCTURED,
                )

    # Count by type for logging
    by_type = defaultdict(int)
    for r in relationships:
        by_type[r["relationship_type"]] += 1
    logger.info("Relationship extraction summary:")
    for rtype, count in sorted(by_type.items()):
        logger.info("  %-30s : %d", rtype, count)
    logger.info("  Skipped relationships      : %d", len(skipped))

    return {
        "relationships": relationships,
        "skipped":        skipped,
        "counts_by_type": dict(by_type),
    }

