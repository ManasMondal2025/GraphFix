"""
embed_chunks.py — Dataset A, Step 2
Generates sentence embeddings for all repair-step chunks using
sentence-transformers/all-MiniLM-L6-v2 (CPU-safe, 384-dim).

Outputs:
  data/vector_dataset/embeddings.npy   — float32 array (N x 384)
  data/vector_dataset/chunk_ids.json   — ordered list of chunk_id strings
"""

import json
import logging
import numpy as np
from pathlib import Path
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

MODEL_NAME  = "sentence-transformers/all-MiniLM-L6-v2"
BATCH_SIZE  = 128
OUT_DIR     = Path("data/vector_dataset")
EMB_PATH    = OUT_DIR / "embeddings.npy"
IDS_PATH    = OUT_DIR / "chunk_ids.json"


def embed_chunks(chunks: list[dict]) -> tuple[np.ndarray, list[str]]:
    """
    Embed chunk texts.

    Args:
        chunks: list of dicts from chunk_text.build_chunks()

    Returns:
        (embeddings array [N x D], chunk_id list)
    """
    texts     = [c["chunk_text"] for c in chunks]
    chunk_ids = [c["chunk_id"]   for c in chunks]

    logger.info("Loading embedding model '%s'...", MODEL_NAME)
    model = SentenceTransformer(MODEL_NAME)

    logger.info("Embedding %d chunks in batches of %d...", len(texts), BATCH_SIZE)
    embeddings = model.encode(
        texts,
        batch_size=BATCH_SIZE,
        show_progress_bar=True,
        convert_to_numpy=True,
        normalize_embeddings=True,   # unit-norm → cosine ≡ dot-product
    )

    logger.info("Embedding complete. Shape: %s, dtype: %s", embeddings.shape, embeddings.dtype)
    embeddings = embeddings.astype(np.float32)
    return embeddings, chunk_ids


def save_embeddings(embeddings: np.ndarray, chunk_ids: list[str]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    np.save(EMB_PATH, embeddings)
    with open(IDS_PATH, "w", encoding="utf-8") as fh:
        json.dump(chunk_ids, fh)
    logger.info("Saved %s and %s", EMB_PATH, IDS_PATH)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)-8s %(message)s")
    from chunk_text import build_chunks
    chunks = build_chunks()
    embeddings, chunk_ids = embed_chunks(chunks)
    save_embeddings(embeddings, chunk_ids)
    print(f"✅ Embeddings saved: {embeddings.shape}")

