"""
entity_ids.py
-------------
Stable, deterministic entity ID generation for the Knowledge Graph.

Rules:
  - Manual node   : MAN_{doc_id}
  - RepairStep    : STEP_{doc_id}_{step_id}
  - Canonical Tool: TOOL_{normalized_name_slug}
  - Category      : CAT_{slug}
  - Appliance     : APP_{slug}
  - RepairAction  : ACT_{normalized_verb}
  - Problem       : PROB_{slug}
  - Part          : PART_{slug}
  - Component     : COMP_{slug}
"""

import re
import hashlib


def _slug(text: str, max_len: int = 48) -> str:
    """
    Convert a text string into a stable URL-safe slug for use in entity IDs.
    Lowercase, alphanumeric + underscore only.
    """
    s = text.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    s = s.strip("_")
    if len(s) > max_len:
        # For long names, keep first 32 chars + 8-char hash suffix
        h = hashlib.md5(s.encode()).hexdigest()[:8]
        s = s[:32].rstrip("_") + "_" + h
    return s


def manual_id(doc_id: int) -> str:
    return f"MAN_{doc_id}"


def step_id(doc_id: int, step_id_val: int) -> str:
    return f"STEP_{doc_id}_{step_id_val}"


def tool_id(name: str) -> str:
    return f"TOOL_{_slug(name)}"


def category_id(name: str) -> str:
    return f"CAT_{_slug(name)}"


def appliance_id(name: str) -> str:
    return f"APP_{_slug(name)}"


def action_id(verb: str) -> str:
    return f"ACT_{_slug(verb)}"


def problem_id(text: str) -> str:
    return f"PROB_{_slug(text)}"


def part_id(name: str) -> str:
    return f"PART_{_slug(name)}"


def component_id(name: str) -> str:
    return f"COMP_{_slug(name)}"


def relationship_id(src: str, rel_type: str, tgt: str) -> str:
    """Deterministic relationship ID from source + type + target."""
    raw = f"{src}__{rel_type}__{tgt}"
    h = hashlib.md5(raw.encode()).hexdigest()[:12]
    return f"REL_{h}"

