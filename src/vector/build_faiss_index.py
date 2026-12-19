"""
build_faiss_index.py — Dataset A, Step 3
Builds a FAISS IndexFlatIP (inner-product / cosine with unit-norm vectors)
from pre-computed embeddings.

Inputs:
  data/vector_dataset/embeddings.npy
  data/vector_dataset/chunk_ids.json

Outputs:
  data/vector_dataset/index.faiss
"""

import json
import logging
import numpy as np
import faiss
from pathlib import Path

logger = logging.getLogger(__name__)

OUT_DIR    = Path("data/vector_dataset")
EMB_PATH   = OUT_DIR / "embeddings.npy"
IDS_PATH   = OUT_DIR / "chunk_ids.json"
INDEX_PATH = OUT_DIR / "index.faiss"


def build_index(embeddings: np.ndarray) -> faiss.Index:
    """
    Build a FAISS IndexFlatIP.
    Vectors must be L2-normalised (done in embed_chunks with normalize_embeddings=True).
    Inner product then equals cosine similarity.
    """
    dim = embeddings.shape[1]
    logger.info("Building IndexFlatIP (dim=%d, vectors=%d)...", dim, len(embeddings))
    index = faiss.IndexFlatIP(dim)
    index.add(embeddings)
    logger.info("Index built. Total vectors in index: %d", index.ntotal)
    return index


def save_index(index: faiss.Index) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(INDEX_PATH))
    logger.info("FAISS index saved to %s", INDEX_PATH)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)-8s %(message)s")
    embeddings = np.load(EMB_PATH)
    with open(IDS_PATH, "r", encoding="utf-8") as fh:
        chunk_ids = json.load(fh)
    assert len(chunk_ids) == len(embeddings), "Mismatch between chunk_ids and embeddings"
    index = build_index(embeddings)
    save_index(index)
    print(f"✅ FAISS index ready: {index.ntotal} vectors, dim={embeddings.shape[1]}")

