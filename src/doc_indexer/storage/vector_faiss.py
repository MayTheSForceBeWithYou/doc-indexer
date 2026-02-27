"""Optional FAISS vector store backend (v2).

Install extras: pip install doc-indexer[vector]
"""
from __future__ import annotations

import json
import pickle
from pathlib import Path
from typing import Any


class FAISSStore:
    """Flat FAISS index with an accompanying metadata sidecar."""

    def __init__(self, index_dir: Path, embedding_dim: int = 384) -> None:
        try:
            import faiss
        except ImportError as e:
            raise ImportError(
                "faiss-cpu is required for FAISS indexing. "
                "Install it with: pip install doc-indexer[vector]"
            ) from e

        import faiss as _faiss

        self._faiss = _faiss
        self._dim = embedding_dim
        self._index_path = index_dir / "faiss.index"
        self._meta_path = index_dir / "faiss_meta.pkl"

        if self._index_path.exists():
            self._index = _faiss.read_index(str(self._index_path))
            with open(self._meta_path, "rb") as f:
                self._meta: list[dict[str, Any]] = pickle.load(f)
        else:
            index_dir.mkdir(parents=True, exist_ok=True)
            self._index = _faiss.IndexFlatIP(embedding_dim)  # Inner-product (cosine with normalised vecs)
            self._meta = []

    def add(self, chunk_id: str, embedding: list[float], metadata: dict[str, Any]) -> None:
        import numpy as np

        vec = np.array([embedding], dtype="float32")
        self._faiss.normalize_L2(vec)
        self._index.add(vec)
        self._meta.append({"chunk_id": chunk_id, **metadata})

    def save(self) -> None:
        self._faiss.write_index(self._index, str(self._index_path))
        with open(self._meta_path, "wb") as f:
            pickle.dump(self._meta, f)

    def search(self, query_embedding: list[float], top_k: int = 10) -> list[dict[str, Any]]:
        import numpy as np

        vec = np.array([query_embedding], dtype="float32")
        self._faiss.normalize_L2(vec)
        scores, indices = self._index.search(vec, top_k)
        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx == -1:
                continue
            results.append({"score": float(score), **self._meta[idx]})
        return results

    def count(self) -> int:
        return self._index.ntotal
