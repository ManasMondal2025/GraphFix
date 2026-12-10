"""
extract_entities.py
-------------------
Rule-based entity extraction from the validated MyFixit step records.

Entity types extracted here:
  1. Manual         — from structured metadata (doc_id, title, url)
  2. RepairStep     — from structured metadata (doc_id, step_id, order)
  3. Category       — from category field and ancestors hierarchy
  4. Appliance      — from ancestors and category hierarchy
  5. Tool           — from tools_extracted (step-level, deduplicated canonically)
  6. RepairAction   — from candidate_actions field (validated against text)
  7. Part           — keyword-based extraction from step text
  8. Component      — keyword-based extraction from step text / subject field
  9. Problem        — keyword-based extraction from step text / title / subject

All extractions preserve:
  - source_text (original text that supports the extraction)
  - doc_id and step_id provenance
  - extraction_method label
  - confidence score
"""

import re
import logging
from typing import Dict, List, Tuple, Set
from collections import defaultdict

from entity_ids import (
    manual_id, step_id as make_step_id, tool_id, category_id,
    appliance_id, action_id, problem_id, part_id, component_id
)
from graph_config import (
    CONFIDENCE_STRUCTURED, CONFIDENCE_RULE_BASED, CONFIDENCE_KEYWORD,
    MIN_ENTITY_NAME_LEN
)

logger = logging.getLogger(__name__)

# ─── Part / component keyword pattern ────────────────────────────────────────
PART_KEYWORDS = re.compile(
    r"\b(control\s+board|circuit\s+board|relay|capacitor|motor|pump|valve|switch|"
    r"sensor|belt|hose|seal|gasket|bearing|spring|filter|fuse|resistor|transistor|"
    r"connector|wire|cable|power\s+cord|heating\s+element|thermostat|solenoid|"
    r"impeller|drum|agitator|basket|door\s+lock|lid\s+switch|water\s+inlet\s+valve|"
    r"drain\s+pump|drive\s+belt|idler\s+pulley|shock\s+absorber|tub\s+bearing|"
    r"spider\s+arm|fan\s+blade|compressor|evaporator\s+coil|condenser\s+coil|"
    r"temperature\s+sensor|pressure\s+switch|float\s+switch|timer|start\s+capacitor|"
    r"run\s+capacitor|overload\s+protector|defrost\s+heater|defrost\s+thermostat|"
    r"door\s+gasket|ice\s+maker|dispenser|auger\s+motor|blade|brush\s+roll|"
    r"brush\s+bar|squeegee|rubber\s+seal|o-ring|diaphragm|nozzle|spray\s+arm|"
    r"wash\s+arm|heating\s+coil|grinder\s+burr|grind\s+chamber|brew\s+group|"
    r"boiler|steam\s+wand|group\s+head|portafilter|shower\s+screen|"
    r"PCB|HEPA\s+filter|carbon\s+filter|pre-filter|post-filter)\b",
    re.IGNORECASE,
)

# ─── Problem / symptom keyword pattern ───────────────────────────────────────
PROBLEM_KEYWORDS = re.compile(
    r"\b(not\s+working|won['\u2019]t\s+start|won['\u2019]t\s+turn\s+on|"
    r"not\s+heating|not\s+cooling|not\s+spinning|not\s+draining|"
    r"leaking|leak|water\s+leak|noise|loud\s+noise|vibrating|vibration|"
    r"overheating|overheat|not\s+dispensing|clogged|blocked|seized|"
    r"burnt|burned\s+out|blown\s+fuse|tripping\s+breaker|error\s+code|"
    r"fault\s+code|error\s+light|blinking|flashing|dead|no\s+power|"
    r"won['\u2019]t\s+drain|won['\u2019]t\s+spin|won['\u2019]t\s+fill|"
    r"won['\u2019]t\s+heat|won['\u2019]t\s+cool|won['\u2019]t\s+dispense|"
    r"F-?[A-Z0-9]{1,4}|E[0-9]{1,3})\b",
    re.IGNORECASE,
)

# ─── Component keyword pattern (structural parts, not replaceable parts) ─────
COMPONENT_KEYWORDS = re.compile(
    r"\b(door|lid|panel|front\s+panel|back\s+panel|top\s+panel|bottom\s+panel|"
    r"inner\s+door|outer\s+door|handle|knob|dial|button|display|control\s+panel|"
    r"housing|casing|bracket|frame|stand|base|foot|feet|leg|shelf|drawer|"
    r"tub|drum\s+assembly|motor\s+assembly|pump\s+assembly|cabinet|"
    r"reservoir|tank|bin|container|tray|burner|element|coil|grate|"
    r"rack|basket\s+assembly|spinner|arm|rotor|stator)\b",
    re.IGNORECASE,
)


def normalize_name(name: str) -> str:
    """Lowercase, collapse whitespace for canonical comparison."""
    return re.sub(r"\s+", " ", name.strip().lower())


def _valid_name(name: str) -> bool:
    """Return True if name meets minimum length and is not a stop-word-only string."""
    n = name.strip()
    return len(n) >= MIN_ENTITY_NAME_LEN and bool(re.search(r"[a-zA-Z]", n))


def _extract_appliance_from_ancestors(ancestors: List[str]) -> List[str]:
    """
    The ancestors list goes from most-specific to most-general:
    ['Kenmore Washer', 'Washing Machine', 'Washer and Dryer', 'Appliance', 'Root']
    We skip 'Root' and 'Appliance' (too generic), and use the first
    appliance-type level (not the brand-specific model, which is the category).
    """
    skip = {"root", "appliance"}
    result = []
    for anc in reversed(ancestors):   # most general first
        low = anc.strip().lower()
        if low in skip:
            continue
        result.append(anc.strip())
    return result   # e.g. ['Washer and Dryer', 'Washing Machine', 'Kenmore Washer']


# ─── Main extraction function ─────────────────────────────────────────────────

def extract_all_entities(records: List[Dict]) -> Dict:
    """
    Extract all entity types from the validated step records.

    Returns
    -------
    result : dict with keys:
        'manuals'        : {entity_id -> entity_dict}
        'repair_steps'   : {entity_id -> entity_dict}
        'categories'     : {entity_id -> entity_dict}
        'appliances'     : {entity_id -> entity_dict}
        'tools'          : {entity_id -> entity_dict}
        'repair_actions' : {entity_id -> entity_dict}
        'parts'          : {entity_id -> entity_dict}
        'components'     : {entity_id -> entity_dict}
        'problems'       : {entity_id -> entity_dict}
        'occurrences'    : list of provenance records
        'skipped'        : list of skipped item details
    """
    manuals:        Dict[str, Dict] = {}
    repair_steps:   Dict[str, Dict] = {}
    categories:     Dict[str, Dict] = {}
    appliances:     Dict[str, Dict] = {}
    tools:          Dict[str, Dict] = {}
    repair_actions: Dict[str, Dict] = {}
    parts:          Dict[str, Dict] = {}
    components:     Dict[str, Dict] = {}
    problems:       Dict[str, Dict] = {}
    occurrences:    List[Dict] = []
    skipped:        List[Dict] = []

    # Track provenance: canonical_entity_id -> list of (doc_id, step_id)
    tool_occurrences:    Dict[str, List] = defaultdict(list)
    action_occurrences:  Dict[str, List] = defaultdict(list)
    part_occurrences:    Dict[str, List] = defaultdict(list)
    comp_occurrences:    Dict[str, List] = defaultdict(list)
    problem_occurrences: Dict[str, List] = defaultdict(list)

    for rec in records:
        doc_id  = rec.get("doc_id")
        step_id_val = rec.get("step_id")
        order   = rec.get("order", 0)
        title   = (rec.get("title") or "").strip()
        category = (rec.get("category") or "").strip()
        subject  = (rec.get("subject") or "").strip()
        url      = (rec.get("url") or "").strip()
        text     = (rec.get("text_clean") or rec.get("text_raw") or "").strip()
        ancestors = rec.get("ancestors") or []
        tools_extracted = rec.get("tools_extracted") or []
        candidate_actions = rec.get("candidate_actions") or []

        # Basic guard
        if doc_id is None or step_id_val is None:
            skipped.append({"reason": "missing doc_id or step_id", "record": str(rec)[:200]})
            continue

        # ── 1. Manual node ────────────────────────────────────────────────────
        mid = manual_id(doc_id)
        if mid not in manuals:
            manuals[mid] = {
                "entity_id":        mid,
                "entity_name":      title,
                "entity_type":      "MANUAL",
                "normalized_name":  normalize_name(title),
                "doc_id":           doc_id,
                "step_id":          None,
                "url":              url,
                "category":         category,
                "source_text":      title,
                "extraction_method": "structured_metadata",
                "confidence":       CONFIDENCE_STRUCTURED,
            }

        # ── 2. RepairStep node ────────────────────────────────────────────────
        sid = make_step_id(doc_id, step_id_val)
        if sid not in repair_steps:
            repair_steps[sid] = {
                "entity_id":        sid,
                "entity_name":      f"Step {order} of {title}",
                "entity_type":      "REPAIR_STEP",
                "normalized_name":  f"step_{order}_{normalize_name(title)[:40]}",
                "doc_id":           doc_id,
                "step_id":          step_id_val,
                "order":            order,
                "url":              url,
                "text_clean":       text,
                "is_safety_step":   rec.get("is_safety_step", False),
                "source_text":      text[:300],
                "extraction_method": "structured_metadata",
                "confidence":       CONFIDENCE_STRUCTURED,
            }

        # ── 3. Category nodes (from category field + ancestors) ───────────────
        # Category field (most specific)
        if category and _valid_name(category):
            cid = category_id(category)
            if cid not in categories:
                categories[cid] = {
                    "entity_id":        cid,
                    "entity_name":      category,
                    "entity_type":      "CATEGORY",
                    "normalized_name":  normalize_name(category),
                    "doc_id":           doc_id,
                    "step_id":          None,
                    "source_text":      category,
                    "extraction_method": "structured_metadata",
                    "confidence":       CONFIDENCE_STRUCTURED,
                }
        # Ancestor categories
        for anc in ancestors:
            if anc.strip().lower() in {"root", "appliance"}:
                continue
            if _valid_name(anc):
                cid = category_id(anc)
                if cid not in categories:
                    categories[cid] = {
                        "entity_id":        cid,
                        "entity_name":      anc.strip(),
                        "entity_type":      "CATEGORY",
                        "normalized_name":  normalize_name(anc),
                        "doc_id":           doc_id,
                        "step_id":          None,
                        "source_text":      f"Ancestor: {anc}",
                        "extraction_method": "structured_metadata",
                        "confidence":       CONFIDENCE_STRUCTURED,
                    }

        # ── 4. Appliance nodes (from ancestors, skipping too-generic levels) ──
        app_ancestors = _extract_appliance_from_ancestors(ancestors)
        for app_name in app_ancestors:
            if _valid_name(app_name):
                aid = appliance_id(app_name)
                if aid not in appliances:
                    appliances[aid] = {
                        "entity_id":        aid,
                        "entity_name":      app_name,
                        "entity_type":      "APPLIANCE",
                        "normalized_name":  normalize_name(app_name),
                        "doc_id":           doc_id,
                        "step_id":          None,
                        "source_text":      f"Ancestor hierarchy: {' > '.join(reversed(ancestors))}",
                        "extraction_method": "structured_metadata",
                        "confidence":       CONFIDENCE_STRUCTURED,
                    }

        # ── 5. Tool nodes (from tools_extracted) ─────────────────────────────
        for tool_name in tools_extracted:
            if isinstance(tool_name, str) and _valid_name(tool_name):
                tid = tool_id(tool_name)
                if tid not in tools:
                    tools[tid] = {
                        "entity_id":        tid,
                        "entity_name":      tool_name,
                        "entity_type":      "TOOL",
                        "normalized_name":  normalize_name(tool_name),
                        "doc_id":           doc_id,
                        "step_id":          step_id_val,
                        "source_text":      tool_name,
                        "extraction_method": "structured_field_tools_extracted",
                        "confidence":       CONFIDENCE_STRUCTURED,
                        "occurrence_count": 0,
                    }
                tools[tid]["occurrence_count"] = tools[tid].get("occurrence_count", 0) + 1
                tool_occurrences[tid].append({"doc_id": doc_id, "step_id": step_id_val})

        # ── 6. RepairAction nodes (from candidate_actions, validated) ─────────
        for action_verb in candidate_actions:
            if isinstance(action_verb, str) and _valid_name(action_verb):
                # Validate: verb must literally appear in text (case-insensitive)
                if re.search(r"\b" + re.escape(action_verb) + r"\b", text, re.IGNORECASE):
                    act_id = action_id(action_verb)
                    if act_id not in repair_actions:
                        repair_actions[act_id] = {
                            "entity_id":        act_id,
                            "entity_name":      action_verb.lower(),
                            "entity_type":      "REPAIR_ACTION",
                            "normalized_name":  normalize_name(action_verb),
                            "doc_id":           doc_id,
                            "step_id":          step_id_val,
                            "source_text":      action_verb,
                            "extraction_method": "candidate_actions_validated",
                            "confidence":       CONFIDENCE_RULE_BASED,
                            "occurrence_count": 0,
                        }
                    repair_actions[act_id]["occurrence_count"] = \
                        repair_actions[act_id].get("occurrence_count", 0) + 1
                    action_occurrences[act_id].append({"doc_id": doc_id, "step_id": step_id_val})

        # ── 7. Part nodes (keyword extraction from text) ──────────────────────
        for m in PART_KEYWORDS.finditer(text):
            pname = m.group(0).strip()
            if _valid_name(pname):
                pid_val = part_id(pname)
                if pid_val not in parts:
                    parts[pid_val] = {
                        "entity_id":        pid_val,
                        "entity_name":      pname,
                        "entity_type":      "PART",
                        "normalized_name":  normalize_name(pname),
                        "doc_id":           doc_id,
                        "step_id":          step_id_val,
                        "source_text":      text[max(0, m.start()-40):m.end()+40].strip(),
                        "extraction_method": "keyword_pattern_part",
                        "confidence":       CONFIDENCE_KEYWORD,
                        "occurrence_count": 0,
                    }
                parts[pid_val]["occurrence_count"] = \
                    parts[pid_val].get("occurrence_count", 0) + 1
                part_occurrences[pid_val].append({"doc_id": doc_id, "step_id": step_id_val})

        # ── 8. Component nodes (structural parts from text + subject) ─────────
        # Subject field is a reliable source for components
        if subject and _valid_name(subject):
            cmp_id = component_id(subject)
            if cmp_id not in components:
                components[cmp_id] = {
                    "entity_id":        cmp_id,
                    "entity_name":      subject,
                    "entity_type":      "COMPONENT",
                    "normalized_name":  normalize_name(subject),
                    "doc_id":           doc_id,
                    "step_id":          step_id_val,
                    "source_text":      subject,
                    "extraction_method": "structured_field_subject",
                    "confidence":       CONFIDENCE_STRUCTURED,
                    "occurrence_count": 0,
                }
            components[cmp_id]["occurrence_count"] = \
                components[cmp_id].get("occurrence_count", 0) + 1
            comp_occurrences[cmp_id].append({"doc_id": doc_id, "step_id": step_id_val})

        # Keyword-based component extraction from text
        for m in COMPONENT_KEYWORDS.finditer(text):
            comp_name = m.group(0).strip()
            if _valid_name(comp_name):
                cmp_id = component_id(comp_name)
                if cmp_id not in components:
                    components[cmp_id] = {
                        "entity_id":        cmp_id,
                        "entity_name":      comp_name,
                        "entity_type":      "COMPONENT",
                        "normalized_name":  normalize_name(comp_name),
                        "doc_id":           doc_id,
                        "step_id":          step_id_val,
                        "source_text":      text[max(0, m.start()-40):m.end()+40].strip(),
                        "extraction_method": "keyword_pattern_component",
                        "confidence":       CONFIDENCE_KEYWORD,
                        "occurrence_count": 0,
                    }
                components[cmp_id]["occurrence_count"] = \
                    components[cmp_id].get("occurrence_count", 0) + 1
                comp_occurrences[cmp_id].append({"doc_id": doc_id, "step_id": step_id_val})

        # ── 9. Problem nodes (keyword extraction) ─────────────────────────────
        for m in PROBLEM_KEYWORDS.finditer(text):
            prob_text = m.group(0).strip()
            if _valid_name(prob_text):
                prob_id = problem_id(prob_text)
                if prob_id not in problems:
                    problems[prob_id] = {
                        "entity_id":        prob_id,
                        "entity_name":      prob_text,
                        "entity_type":      "PROBLEM",
                        "normalized_name":  normalize_name(prob_text),
                        "doc_id":           doc_id,
                        "step_id":          step_id_val,
                        "source_text":      text[max(0, m.start()-40):m.end()+40].strip(),
                        "extraction_method": "keyword_pattern_problem",
                        "confidence":       CONFIDENCE_KEYWORD,
                        "occurrence_count": 0,
                    }
                problems[prob_id]["occurrence_count"] = \
                    problems[prob_id].get("occurrence_count", 0) + 1
                problem_occurrences[prob_id].append({"doc_id": doc_id, "step_id": step_id_val})

    # Attach occurrence provenance to canonical entities
    for eid, occ in tool_occurrences.items():
        if eid in tools:
            tools[eid]["occurrences"] = occ
    for eid, occ in action_occurrences.items():
        if eid in repair_actions:
            repair_actions[eid]["occurrences"] = occ
    for eid, occ in part_occurrences.items():
        if eid in parts:
            parts[eid]["occurrences"] = occ
    for eid, occ in comp_occurrences.items():
        if eid in components:
            components[eid]["occurrences"] = occ
    for eid, occ in problem_occurrences.items():
        if eid in problems:
            problems[eid]["occurrences"] = occ

    logger.info("Entity extraction summary:")
    logger.info("  Manuals        : %d", len(manuals))
    logger.info("  RepairSteps    : %d", len(repair_steps))
    logger.info("  Categories     : %d", len(categories))
    logger.info("  Appliances     : %d", len(appliances))
    logger.info("  Tools          : %d", len(tools))
    logger.info("  RepairActions  : %d", len(repair_actions))
    logger.info("  Parts          : %d", len(parts))
    logger.info("  Components     : %d", len(components))
    logger.info("  Problems       : %d", len(problems))
    logger.info("  Skipped records: %d", len(skipped))

    return {
        "manuals":        manuals,
        "repair_steps":   repair_steps,
        "categories":     categories,
        "appliances":     appliances,
        "tools":          tools,
        "repair_actions": repair_actions,
        "parts":          parts,
        "components":     components,
        "problems":       problems,
        "skipped":        skipped,
    }

