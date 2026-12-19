"""
run_vector_pipeline.py — Dataset A single-command entry point
Runs the full 5-step vector dataset pipeline:
  1. chunk_text.py      — build text chunks
  2. embed_chunks.py    — generate embeddings
  3. build_faiss_index.py — build FAISS index
  4. save_metadata.py   — save metadata + update mapping CSV
  5. validate_vector_dataset.py — validate outputs

Usage:
  python src/vector/run_vector_pipeline.py

Outputs:
  data/vector_dataset/embeddings.npy
  data/vector_dataset/chunk_ids.json
  data/vector_dataset/index.faiss
  data/vector_dataset/chunks_metadata.json
  data/graph_dataset/vector_graph_mapping.csv  (chunk_id column filled)
  data/reports/vector_dataset_validation.json
"""

import json
import logging
import sys
import time
from pathlib import Path

# --- project root on sys.path ---
ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src" / "vector"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

VECTOR_DIR = ROOT / "data" / "vector_dataset"
REPORTS_DIR = ROOT / "data" / "reports"


def _guard_dataset_a():
    """Never overwrite an existing Dataset A."""
    index_path = VECTOR_DIR / "index.faiss"
    if index_path.exists():
        logger.error(
            "Dataset A already exists at %s. "
            "Delete it manually if you want to rebuild.",
            index_path,
        )
        sys.exit(1)


def main():
    t0 = time.time()
    print()
    print("=" * 60)
    print("  Dataset A — Vector Dataset Build Pipeline")
    print("  GraphRAG Home Appliance Project")
    print("=" * 60)

    _guard_dataset_a()

    # Step 1: Build chunks
    print("\n── Step 1: Building text chunks ──")
    from chunk_text import build_chunks
    chunks = build_chunks(ROOT / "data" / "processed" / "appliance_repair_steps_validated.json")
    print(f"  Built {len(chunks)} chunks")

    # Step 2: Embed chunks
    print("\n── Step 2: Generating embeddings ──")
    from embed_chunks import embed_chunks, save_embeddings
    embeddings, chunk_ids = embed_chunks(chunks)
    save_embeddings(embeddings, chunk_ids)
    print(f"  Embeddings: {embeddings.shape}, saved to {VECTOR_DIR}/embeddings.npy")

    # Step 3: Build FAISS index
    print("\n── Step 3: Building FAISS index ──")
    from build_faiss_index import build_index, save_index
    index = build_index(embeddings)
    save_index(index)
    print(f"  FAISS index: {index.ntotal} vectors, dim={index.d}")

    # Step 4: Save metadata + update mapping
    print("\n── Step 4: Saving metadata & updating vector_graph_mapping.csv ──")
    from save_metadata import save_metadata, update_vector_graph_mapping
    save_metadata(chunks)
    update_vector_graph_mapping(chunks)
    print(f"  Metadata saved for {len(chunks)} chunks")

    # Step 5: Validate
    print("\n── Step 5: Validating vector dataset ──")
    from validate_vector_dataset import run_validation
    report = run_validation()
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORTS_DIR / "vector_dataset_validation.json"
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)

    checks = report["checks"]
    for name, result in checks.items():
        status = result.get("status", "?")
        icon   = "✅" if status == "PASS" else ("⚠️ " if status == "WARN" else "❌")
        print(f"  {icon} {name}: {status}")

    elapsed = time.time() - t0
    print()
    print("=" * 60)
    if report["passed"]:
        print(f"✅  Dataset A build complete! ({elapsed:.1f}s)")
    else:
        print(f"❌  Dataset A build FAILED — check report at {out}")
    print(f"   Total chunks       : {len(chunks)}")
    print(f"   Embedding dim      : {embeddings.shape[1]}")
    print(f"   FAISS index vectors: {index.ntotal}")
    print(f"   Output dir         : {VECTOR_DIR}")
    print(f"   Validation report  : {out}")
    print("=" * 60)
    print()

    if not report["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()

