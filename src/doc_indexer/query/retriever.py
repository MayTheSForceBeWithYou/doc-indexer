"""Retrieval interface: keyword (FTS), optional semantic, and hybrid."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from doc_indexer.config import Config
from doc_indexer.storage.sqlite_fts import SQLiteFTS


def _escape_fts_query(query: str) -> str:
    """Build an FTS5 MATCH expression from a user query.

    Strategy:
    - Quoted phrases are passed through as phrase matches.
    - Single words become prefix-matched tokens joined with OR so that
      documents containing ANY of the terms are returned (ranked by BM25
      which naturally boosts docs with more matching terms).
    """
    # If user wrapped the whole thing in quotes, treat as phrase
    stripped = query.strip()
    if stripped.startswith('"') and stripped.endswith('"') and len(stripped) > 2:
        return stripped

    tokens = stripped.replace('"', '').split()
    if not tokens:
        return '""'

    # Join with OR; prefix-match the last token for responsive feel
    terms = [f'"{tok}"' for tok in tokens[:-1]]
    terms.append(f'"{tokens[-1]}"*')
    return " OR ".join(terms)


def keyword_search(
    query: str,
    db: SQLiteFTS,
    top_k: int = 10,
    service_area: str | None = None,
) -> list[dict[str, Any]]:
    """Run FTS5 keyword search and return ranked hits."""
    safe_query = _escape_fts_query(query)
    try:
        hits = db.search(safe_query, top_k=top_k, service_area=service_area)
    except Exception:
        # Fall back to plain query if FTS syntax fails
        hits = db.search(query, top_k=top_k, service_area=service_area)
    # Normalise score to [0, 1]; BM25 values are negative (more negative = better)
    if hits:
        min_score = min(h["score"] for h in hits)
        max_score = max(h["score"] for h in hits)
        span = abs(min_score - max_score) or 1.0
        for h in hits:
            h["fts_score"] = (h["score"] - min_score) / span  # 0 = worst, 1 = best
    return hits


def retrieve(
    query: str,
    cfg: Config,
    top_k: int = 10,
    service_area: str | None = None,
) -> list[dict[str, Any]]:
    """High-level retrieval: FTS only in v1 (hybrid if vector enabled in v2)."""
    with SQLiteFTS(cfg.db_path) as db:
        hits = keyword_search(query, db, top_k=top_k, service_area=service_area)

    if cfg.indexing.vector.enabled and cfg.ranking.hybrid:
        # v2 placeholder: merge semantic results here
        pass

    return hits
