"""
validate_vector_dataset.py — Dataset A, Step 5
Validates the completed vector dataset:
  - FAISS index loads and returns sane results
  - embeddings.npy shape matches chunk_ids.json length
  - chunks_metadata.json has the same entries
  - vector_graph_mapping.csv has chunk_ids filled

Outputs a validation report to data/reports/vector_dataset_validation.json
"""

import json
import logging
import numpy as np
import faiss
from pathlib import Path
from datetime import datetime

logger = logging.getLogger(__name__)

VECTOR_DIR   = Path("data/vector_dataset")
GRAPH_DIR    = Path("data/graph_dataset")
REPORTS_DIR  = Path("data/reports")


def run_validation() -> dict:
    report = {
        "timestamp": datetime.now().isoformat(),
        "checks": {},
        "summary": {},
        "passed": False,
    }
    checks = report["checks"]
    all_ok = True

    # 1. embeddings.npy exists and has correct shape
    emb_path = VECTOR_DIR / "embeddings.npy"
    if emb_path.exists():
        emb = np.load(emb_path)
        checks["embeddings_shape"] = {
            "status": "PASS" if emb.ndim == 2 and emb.shape[1] == 384 else "FAIL",
            "shape": list(emb.shape),
            "dtype": str(emb.dtype),
        }
        n_emb = emb.shape[0]
    else:
        checks["embeddings_shape"] = {"status": "FAIL", "error": "File not found"}
        n_emb = -1
        all_ok = False

    # 2. chunk_ids.json length matches embeddings
    ids_path = VECTOR_DIR / "chunk_ids.json"
    if ids_path.exists():
        with open(ids_path, encoding="utf-8") as fh:
            chunk_ids = json.load(fh)
        match = len(chunk_ids) == n_emb
        checks["chunk_ids_length"] = {
            "status": "PASS" if match else "FAIL",
            "length": len(chunk_ids),
            "expected": n_emb,
        }
        if not match:
            all_ok = False
    else:
        checks["chunk_ids_length"] = {"status": "FAIL", "error": "File not found"}
        chunk_ids = []
        all_ok = False

    # 3. FAISS index loads and ntotal matches
    idx_path = VECTOR_DIR / "index.faiss"
    if idx_path.exists():
        index = faiss.read_index(str(idx_path))
        match = index.ntotal == n_emb
        checks["faiss_index"] = {
            "status": "PASS" if match else "FAIL",
            "ntotal": index.ntotal,
            "d": index.d,
        }
        if not match:
            all_ok = False
    else:
        checks["faiss_index"] = {"status": "FAIL", "error": "File not found"}
        index = None
        all_ok = False

    # 4. FAISS search sanity (query first vector)
    if index is not None and n_emb > 0:
        query = np.load(emb_path)[0:1]
        scores, indices = index.search(query, k=5)
        top_hit = int(indices[0][0])
        sanity_ok = top_hit == 0 and float(scores[0][0]) > 0.99
        checks["faiss_search_sanity"] = {
            "status": "PASS" if sanity_ok else "WARN",
            "top_hit_index": top_hit,
            "top_score": round(float(scores[0][0]), 6),
        }
    else:
        checks["faiss_search_sanity"] = {"status": "SKIP"}

    # 5. chunks_metadata.json coverage
    meta_path = VECTOR_DIR / "chunks_metadata.json"
    if meta_path.exists():
        with open(meta_path, encoding="utf-8") as fh:
            metadata = json.load(fh)
        match = len(metadata) == n_emb
        checks["metadata_coverage"] = {
            "status": "PASS" if match else "FAIL",
            "entries": len(metadata),
            "expected": n_emb,
        }
        if not match:
            all_ok = False
    else:
        checks["metadata_coverage"] = {"status": "FAIL", "error": "File not found"}
        all_ok = False

    # 6. vector_graph_mapping.csv chunk_id fill rate
    import csv
    mapping_path = GRAPH_DIR / "vector_graph_mapping.csv"
    if mapping_path.exists():
        with open(mapping_path, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        filled = sum(1 for r in rows if r.get("chunk_id", "").strip())
        fill_rate = filled / len(rows) if rows else 0
        checks["vector_graph_mapping"] = {
            "status": "PASS" if fill_rate == 1.0 else "WARN",
            "total_rows": len(rows),
            "chunk_ids_filled": filled,
            "fill_rate": round(fill_rate, 4),
        }
    else:
        checks["vector_graph_mapping"] = {"status": "SKIP", "note": "File not found"}

    report["summary"] = {
        "total_chunks": n_emb,
        "embedding_dim": 384,
        "index_type": "IndexFlatIP (cosine similarity)",
        "model": "sentence-transformers/all-MiniLM-L6-v2",
        "all_checks_passed": all_ok,
    }
    report["passed"] = all_ok
    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)-8s %(message)s")
    report = run_validation()
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORTS_DIR / "vector_dataset_validation.json"
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    print(json.dumps(report, indent=2))
    status = "✅ PASSED" if report["passed"] else "❌ FAILED"
    print(f"\n{status} — Report saved to {out}")

