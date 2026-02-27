"""Hybrid ranking: merge FTS BM25 scores with optional semantic scores."""
from __future__ import annotations

from typing import Any


def hybrid_rank(
    fts_results: list[dict[str, Any]],
    semantic_results: list[dict[str, Any]],
    bm25_weight: float = 0.7,
    semantic_weight: float = 0.3,
    top_k: int = 10,
) -> list[dict[str, Any]]:
    """Merge FTS and semantic results by chunk_id using weighted score fusion.

    Both result lists are expected to have normalised scores in [0, 1]
    where 1 = most relevant.
    """
    scores: dict[str, dict[str, Any]] = {}

    for hit in fts_results:
        cid = hit["chunk_id"]
        scores.setdefault(cid, dict(hit))
        scores[cid]["fts_score"] = hit.get("fts_score", 0.0)
        scores[cid]["semantic_score"] = 0.0

    for hit in semantic_results:
        cid = hit["chunk_id"]
        scores.setdefault(cid, dict(hit))
        scores[cid]["semantic_score"] = hit.get("semantic_score", 0.0)
        if "fts_score" not in scores[cid]:
            scores[cid]["fts_score"] = 0.0

    for cid, rec in scores.items():
        rec["hybrid_score"] = (
            bm25_weight * rec["fts_score"]
            + semantic_weight * rec["semantic_score"]
        )

    ranked = sorted(scores.values(), key=lambda r: r["hybrid_score"], reverse=True)
    return ranked[:top_k]
