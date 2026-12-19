"""
chunk_text.py — Dataset A, Step 1
Loads the validated repair steps JSON and builds one text chunk per step.

Chunk format:
  "Title: {title}\nCategory: {category}\nStep {order}: {text_clean}\nTools: {tools}\nActions: {actions}"

Chunk ID: STEP_{doc_id}_{step_id}  — matches vector_graph_mapping.csv entity_id column.
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

SOURCE_PATH = Path("data/processed/appliance_repair_steps_validated.json")


def _safe(value, default=""):
    """Return a clean string from various cell types."""
    if value is None:
        return default
    s = str(value).strip()
    return s if s not in ("", "nan", "None", "NaN") else default


def build_chunks(source_path: Path = SOURCE_PATH) -> list[dict]:
    """
    Build a list of chunk dicts from the validated JSON.

    Returns:
        List of dicts with keys:
          chunk_id, doc_id, step_id, order, title, category, subject,
          text_clean, tools, actions, source_url, chunk_text
    """
    logger.info("Loading validated steps from %s", source_path)
    with open(source_path, "r", encoding="utf-8") as fh:
        records = json.load(fh)
    logger.info("Loaded %d records", len(records))

    chunks = []
    seen_ids = set()

    for rec in records:
        doc_id  = str(rec.get("doc_id", "")).strip()
        step_id = str(rec.get("step_id", "")).strip()

        if not doc_id or not step_id:
            logger.warning("Skipping record missing doc_id/step_id: %s", rec)
            continue

        chunk_id = f"STEP_{doc_id}_{step_id}"
        if chunk_id in seen_ids:
            logger.warning("Duplicate chunk_id %s — skipping", chunk_id)
            continue
        seen_ids.add(chunk_id)

        title    = _safe(rec.get("title"))
        category = _safe(rec.get("category"))
        subject  = _safe(rec.get("subject"))
        order    = _safe(rec.get("order"))
        text     = _safe(rec.get("text_clean"))
        tools    = _safe(rec.get("tools_list") or rec.get("tools") or rec.get("tools_extracted"))
        actions  = _safe(rec.get("actions_list") or rec.get("actions") or rec.get("candidate_actions"))
        url      = _safe(rec.get("url") or rec.get("source_url"))

        # Build human-readable chunk text
        parts = []
        if title:
            parts.append(f"Title: {title}")
        if category:
            parts.append(f"Category: {category}")
        if subject and subject != title:
            parts.append(f"Subject: {subject}")
        step_line = f"Step {order}: {text}" if order else text
        if step_line:
            parts.append(step_line)
        if tools:
            parts.append(f"Tools: {tools}")
        if actions:
            parts.append(f"Actions: {actions}")

        chunk_text = "\n".join(parts).strip()
        if not chunk_text:
            logger.warning("Empty chunk for %s — skipping", chunk_id)
            continue

        chunks.append({
            "chunk_id":   chunk_id,
            "doc_id":     doc_id,
            "step_id":    step_id,
            "order":      order,
            "title":      title,
            "category":   category,
            "subject":    subject,
            "text_clean": text,
            "tools":      tools,
            "actions":    actions,
            "source_url": url,
            "chunk_text": chunk_text,
        })

    logger.info("Built %d text chunks (from %d records)", len(chunks), len(records))
    return chunks


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)-8s %(message)s")
    chunks = build_chunks()
    # Quick sanity
    print(f"Total chunks: {len(chunks)}")
    print("Sample chunk:")
    print(chunks[0]["chunk_text"][:400])

