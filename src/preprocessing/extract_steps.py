"""
extract_steps.py
----------------
Flatten nested MyFixit guide JSON into one record per repair step.

Preserves all fields required for GraphRAG construction:
  doc_id, title, category, subject, step_id, order,
  text_raw, text_clean, toolbox, tools_extracted, url, ancestors
"""

import logging
from typing import List, Dict, Tuple

from clean_text import clean_step_text, clean_tools, clean_toolbox

logger = logging.getLogger(__name__)


def extract_steps(
    guides: List[Dict],
) -> Tuple[List[Dict], int, int]:
    """
    Flatten all guides into step-level records.

    Parameters
    ----------
    guides : list of raw guide dicts loaded from Appliance.json

    Returns
    -------
    records       : flat list of step-level dicts
    skipped_guides: number of guides skipped due to missing required fields
    skipped_steps : number of steps skipped due to missing required fields / empty text
    """
    records = []
    skipped_guides = 0
    skipped_steps = 0

    for guide in guides:
        guide_id = guide.get("Guidid")
        title    = (guide.get("Title") or "").strip()
        category = (guide.get("Category") or "").strip()
        url      = (guide.get("Url") or "").strip()
        subject  = (guide.get("Subject") or "").strip()
        steps    = guide.get("Steps") or []
        ancestors = guide.get("Ancestors") or []

        # Guide-level validity: must have ID, title, URL and at least one step
        if guide_id is None or not title or not url or not steps:
            skipped_guides += 1
            logger.debug("Skipped guide %s: missing required fields", guide_id)
            continue

        # Guide-level toolbox (manual-wide tools)
        toolbox_names = clean_toolbox(guide.get("Toolbox") or [])

        for step in steps:
            step_id  = step.get("StepId")
            order    = step.get("Order")
            text_raw = step.get("Text_raw", "")
            text_clean = clean_step_text(text_raw)

            # Step-level tools (NLP-extracted by MyFixit pipeline)
            tools_extracted = clean_tools(step.get("Tools_extracted") or [])

            # Step-level validity
            if step_id is None or order is None or not text_clean:
                skipped_steps += 1
                logger.debug(
                    "Skipped step %s in guide %s: missing id/order or empty text",
                    step_id, guide_id
                )
                continue

            records.append({
                "doc_id":          guide_id,
                "title":           title,
                "category":        category,
                "subject":         subject,
                "step_id":         step_id,
                "order":           order,
                "text_raw":        text_raw,
                "text_clean":      text_clean,
                "toolbox":         toolbox_names,
                "tools_extracted": tools_extracted,
                "url":             url,
                "ancestors":       ancestors,
            })

    logger.info(
        "Extracted %d step records (skipped %d guides, %d steps)",
        len(records), skipped_guides, skipped_steps
    )
    return records, skipped_guides, skipped_steps

