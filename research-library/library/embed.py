"""Optional chunk embeddings with the workspace's local bge model (same model
as ICE). Slow on a laptop CPU (~1-2 chunks/s), so it is a separate, resumable
step: `python -m library embed`. Search works without it (BM25 only)."""
from __future__ import annotations

import os

import numpy as np

MODEL = os.getenv("LIBRARY_EMBED_MODEL", "BAAI/bge-base-en-v1.5")
_PREFIX = "Represent this sentence for searching relevant passages: "
_model = None


def _get():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer(MODEL, device="cpu")
    return _model


def embed_texts(texts: list[str], query: bool = False) -> np.ndarray:
    texts = [(_PREFIX + t) if query else t[:1500] for t in texts]
    return np.asarray(_get().encode(texts, normalize_embeddings=True, batch_size=16, show_progress_bar=False),
                      dtype=np.float32)


def embed_pending(conn, limit: int = 100000, log=print) -> int:
    rows = conn.execute("SELECT c.chunk_id, c.text FROM chunks c LEFT JOIN embeddings e ON e.chunk_id=c.chunk_id "
                        "WHERE e.chunk_id IS NULL LIMIT ?", (limit,)).fetchall()
    done = 0
    for k in range(0, len(rows), 32):
        batch = rows[k:k + 32]
        vecs = embed_texts([r["text"] for r in batch])
        conn.executemany("INSERT OR REPLACE INTO embeddings (chunk_id, model, vector) VALUES (?,?,?)",
                         [(r["chunk_id"], MODEL, v.tobytes()) for r, v in zip(batch, vecs)])
        conn.commit()
        done += len(batch)
        log(f"  embedded {done}/{len(rows)}")
    return done
