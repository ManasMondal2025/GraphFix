"""
save_metadata.py — Dataset A, Step 4
Saves a comprehensive metadata store for every chunk.
Also updates vector_graph_mapping.csv to fill in the chunk_id column.

Outputs:
  data/vector_dataset/chunks_metadata.json
  data/graph_dataset/vector_graph_mapping.csv  (chunk_id column filled)
"""

import csv
import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

OUT_DIR      = Path("data/vector_dataset")
META_PATH    = OUT_DIR / "chunks_metadata.json"
MAPPING_PATH = Path("data/graph_dataset/vector_graph_mapping.csv")


def save_metadata(chunks: list[dict]) -> None:
    """Write chunks_metadata.json — one entry per chunk."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    metadata = {}
    for c in chunks:
        metadata[c["chunk_id"]] = {
            "doc_id":     c["doc_id"],
            "step_id":    c["step_id"],
            "order":      c["order"],
            "title":      c["title"],
            "category":   c["category"],
            "subject":    c["subject"],
            "text_clean": c["text_clean"],
            "tools":      c["tools"],
            "actions":    c["actions"],
            "source_url": c["source_url"],
            "chunk_text": c["chunk_text"],
        }
    with open(META_PATH, "w", encoding="utf-8") as fh:
        json.dump(metadata, fh, ensure_ascii=False, indent=2)
    logger.info("Saved metadata for %d chunks → %s", len(metadata), META_PATH)


def update_vector_graph_mapping(chunks: list[dict]) -> None:
    """
    Fill in the chunk_id column of vector_graph_mapping.csv.
    The file already has entity_id = STEP_{doc_id}_{step_id}; we map
    chunk_id = same value (1-to-1 correspondence).
    """
    if not MAPPING_PATH.exists():
        logger.warning("vector_graph_mapping.csv not found at %s", MAPPING_PATH)
        return

    # Build lookup: entity_id → chunk_id
    lookup = {c["chunk_id"]: c["chunk_id"] for c in chunks}  # entity_id == chunk_id

    with open(MAPPING_PATH, "r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        rows   = list(reader)
        fields = reader.fieldnames or []

    if "chunk_id" not in fields:
        fields = list(fields) + ["chunk_id"]

    updated = 0
    for row in rows:
        eid = row.get("entity_id", "")
        if eid in lookup:
            row["chunk_id"] = lookup[eid]
            updated += 1

    with open(MAPPING_PATH, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    logger.info("Updated %d rows in vector_graph_mapping.csv", updated)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)-8s %(message)s")
    import sys
    sys.path.insert(0, "src/vector")
    from chunk_text import build_chunks
    chunks = build_chunks()
    save_metadata(chunks)
    update_vector_graph_mapping(chunks)
    print(f"✅ Metadata saved for {len(chunks)} chunks")

