"""Optional Chroma vector store backend (v2).

Install extras: pip install doc-indexer[vector]
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


class ChromaStore:
    """Thin wrapper around ChromaDB for chunk embeddings."""

    def __init__(self, persist_dir: Path, collection: str = "chunks") -> None:
        try:
            import chromadb
        except ImportError as e:
            raise ImportError(
                "chromadb is required for vector indexing. "
                "Install it with: pip install doc-indexer[vector]"
            ) from e

        self._client = chromadb.PersistentClient(path=str(persist_dir))
        self._collection = self._client.get_or_create_collection(
            name=collection,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert(
        self,
        chunk_id: str,
        text: str,
        metadata: dict[str, Any],
        embedding: list[float] | None = None,
    ) -> None:
        kwargs: dict[str, Any] = {
            "ids": [chunk_id],
            "documents": [text],
            "metadatas": [metadata],
        }
        if embedding is not None:
            kwargs["embeddings"] = [embedding]
        self._collection.upsert(**kwargs)

    def search(self, query: str, top_k: int = 10) -> list[dict[str, Any]]:
        results = self._collection.query(query_texts=[query], n_results=top_k)
        hits = []
        for i, chunk_id in enumerate(results["ids"][0]):
            hits.append(
                {
                    "chunk_id": chunk_id,
                    "text": results["documents"][0][i],
                    "metadata": results["metadatas"][0][i],
                    "distance": results["distances"][0][i],
                }
            )
        return hits

    def delete(self, chunk_id: str) -> None:
        self._collection.delete(ids=[chunk_id])

    def count(self) -> int:
        return self._collection.count()
