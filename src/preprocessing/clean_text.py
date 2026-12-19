"""
clean_text.py
-------------
Text cleaning utilities for MyFixit repair step text.

Removes wiki markup noise while preserving all technical content:
measurements, model numbers, tool names, error codes, casing.
"""

import re
import unicodedata
from typing import List

# --- compiled regex patterns ---
WHITESPACE_RE        = re.compile(r"\s+")
REPEAT_DOTS_RE       = re.compile(r"\.{4,}")
REPEAT_PUNCT_RE      = re.compile(r"([!?])\1{1,}")
HTML_TAG_RE          = re.compile(r"<[^>]+>")
WIKI_LINK_RE         = re.compile(r"\[\[([^\]|]*)\|([^\]]*)\]\]")   # [[Topic:X|Label]] -> Label
WIKI_LINK_NOLABEL_RE = re.compile(r"\[\[([^\]]*)\]\]")               # [[Topic:X]]        -> Topic:X
WIKI_EMPHASIS_RE     = re.compile(r"'{2,}")                          # '' / ''' / ''''' markup
NEWLINE_RE           = re.compile(r"[\r\n]+")

QUOTE_MAP = {
    "\u2018": "'", "\u2019": "'",   # curly single quotes  -> straight apostrophe
    "\u201c": '"', "\u201d": '"',   # curly double quotes  -> straight quote
    "\u2013": "-", "\u2014": "-",   # en/em dash           -> hyphen
    "\u00a0": " ",                  # non-breaking space   -> regular space
    "\u00b7": " ",                  # middle dot           -> space
}


def clean_step_text(text: str) -> str:
    """
    Clean a single repair step's raw text.

    Operations (in order):
    1. NFKC unicode normalisation
    2. Smart quotes / special chars -> ASCII equivalents
    3. Strip HTML tags (defensive)
    4. Resolve wiki links: [[Topic:X|Label]] -> Label, [[Topic:X]] -> Topic:X
    5. Strip wiki bold/italic markup (''/'''/''''')
    6. Collapse whitespace and newlines
    7. Collapse repeated dots (....  -> ...)
    8. Collapse repeated punctuation (!!! -> !, ??? -> ?)

    Preserves: original casing, numbers, measurements (9/32", 1"), tool and
    part names, model numbers, error codes.
    """
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    for old, new in QUOTE_MAP.items():
        t = t.replace(old, new)
    t = HTML_TAG_RE.sub(" ", t)
    t = WIKI_LINK_RE.sub(r"\2", t)
    t = WIKI_LINK_NOLABEL_RE.sub(r"\1", t)
    t = WIKI_EMPHASIS_RE.sub("", t)
    t = NEWLINE_RE.sub(" ", t)
    t = WHITESPACE_RE.sub(" ", t)
    t = REPEAT_DOTS_RE.sub("...", t)
    t = REPEAT_PUNCT_RE.sub(r"\1", t)
    return t.strip()


def clean_tools(tool_list) -> List[str]:
    """
    Clean a step's tool list.

    - Drops 'NA' sentinels (= no tool identified by MyFixit's pipeline)
    - Drops blank entries
    - De-duplicates case-insensitively while preserving first-seen casing
    """
    if not tool_list:
        return []
    cleaned, seen = [], set()
    for tool in tool_list:
        name = (tool or "").strip()
        if not name or name.upper() == "NA":
            continue
        key = name.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(name)
    return cleaned


def clean_toolbox(toolbox: list) -> List[str]:
    """
    Extract tool names from the guide-level Toolbox list.

    Each Toolbox entry is a dict with 'Name', 'Url', 'Thumbnail'.
    Returns a deduplicated, cleaned list of tool name strings.
    """
    if not toolbox:
        return []
    names, seen = [], set()
    for item in toolbox:
        name = (item.get("Name") or "").strip()
        if not name or name.upper() == "NA":
            continue
        key = name.lower()
        if key not in seen:
            seen.add(key)
            names.append(name)
    return names

