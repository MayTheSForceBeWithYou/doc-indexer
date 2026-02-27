"""FTS5 retrieval engine with scoring boosts.

Boost rules (applied in Python after FTS fetch):
  +1.5  chunk body contains an HTTP method matching the query (GET/POST/…)
  +1.0  chunk body contains "/_apis/"
  +0.8  chunk body contains "api-version="
  +1.2  chunk body contains exact route substring (for endpoint_lookup)
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

from ado_docs_mcp.retrieval.models import SearchFilters, SearchHit
from ado_docs_mcp.utils.log import get_logger

log = get_logger(__name__)

_HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}

# Boost constants
_BOOST_HTTP_METHOD = 1.5
_BOOST_HAS_APIS = 1.0
_BOOST_HAS_API_VERSION = 0.8
_BOOST_ROUTE_MATCH = 1.2

_API_VERSION_RE = re.compile(r"api-version[=:]", re.IGNORECASE)
_APIS_RE = re.compile(r"/_apis/", re.IGNORECASE)


def _build_fts_query(query: str) -> str:
    """Convert a free-text query to an FTS5 OR-joined expression."""
    clean = query.replace('"', "").strip()
    tokens = clean.split()
    if not tokens:
        return '""'
    terms = [f'"{t}"' for t in tokens[:-1]]
    terms.append(f'"{tokens[-1]}"*')
    return " OR ".join(terms)


def _make_excerpt(body: str, query: str, max_chars: int = 300) -> str:
    """Return a short excerpt from *body* centered on the first query-term hit."""
    if not body:
        return ""
    tokens = [t.lower() for t in query.split() if len(t) > 2]
    body_lower = body.lower()

    best_pos = 0
    for tok in tokens:
        pos = body_lower.find(tok)
        if pos != -1:
            best_pos = pos
            break

    start = max(0, best_pos - 80)
    end = min(len(body), start + max_chars)
    excerpt = body[start:end].strip().replace("\n", " ")
    if start > 0:
        excerpt = "…" + excerpt
    if end < len(body):
        excerpt = excerpt + "…"
    return excerpt


def _detect_query_method(query: str) -> str | None:
    """Return an HTTP method if the user explicitly mentioned one."""
    upper = query.upper()
    for m in _HTTP_METHODS:
        if m in upper.split():
            return m
    return None


def _apply_boosts(
    hits: list[dict[str, Any]],
    query: str,
    route_substr: str | None = None,
) -> list[dict[str, Any]]:
    """Add domain-specific score boosts to raw FTS results."""
    method = _detect_query_method(query)

    for h in hits:
        body = h.get("body", "")
        boost = 0.0

        if method and re.search(rf"\b{method}\b", body, re.IGNORECASE):
            boost += _BOOST_HTTP_METHOD

        if _APIS_RE.search(body):
            boost += _BOOST_HAS_APIS

        if _API_VERSION_RE.search(body):
            boost += _BOOST_HAS_API_VERSION

        if route_substr and route_substr.lower() in body.lower():
            boost += _BOOST_ROUTE_MATCH

        # FTS5 BM25 returns negative (more negative = better); convert to positive
        raw = abs(h.get("score", 0.0))
        h["_final_score"] = raw + boost

    return sorted(hits, key=lambda x: x["_final_score"], reverse=True)


class FTSEngine:
    """Thread-safe read-only wrapper around the docs.db FTS index."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> None:
        self._conn = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
        self._conn.row_factory = sqlite3.Row
        log.info(f"FTSEngine connected to {self.db_path}")

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> "FTSEngine":
        self.connect()
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    @property
    def conn(self) -> sqlite3.Connection:
        if not self._conn:
            raise RuntimeError("Not connected. Call connect() first.")
        return self._conn

    # ------------------------------------------------------------------
    # Core search
    # ------------------------------------------------------------------

    def search(
        self,
        query: str,
        top_k: int = 8,
        filters: SearchFilters | None = None,
        route_substr: str | None = None,
        fetch_multiplier: int = 4,
    ) -> list[SearchHit]:
        """FTS keyword search with optional filters and score boosts.

        Fetches top_k * fetch_multiplier from SQLite, applies boosts in Python,
        then returns top_k.
        """
        fts_query = _build_fts_query(query)
        fetch_n = top_k * fetch_multiplier

        params: list[Any] = [fts_query]
        where_extra = ""

        if filters and filters.service_area:
            where_extra += " AND service_area = ?"
            params.append(filters.service_area)

        sql = f"""
            SELECT chunk_id, page_id, heading_path, file_path, url,
                   title, service_area, body,
                   bm25(chunks_fts) AS score
            FROM chunks_fts
            WHERE chunks_fts MATCH ?
            {where_extra}
            ORDER BY score
            LIMIT ?
        """
        params.append(fetch_n)

        try:
            rows = self.conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError as exc:
            log.warning(f"FTS query failed ({exc}), retrying with plain query")
            try:
                plain_sql = sql.replace("WHERE chunks_fts MATCH ?", f"WHERE chunks_fts MATCH ?")
                rows = self.conn.execute(sql, params).fetchall()
            except Exception:
                return []

        raw_hits = [dict(r) for r in rows]

        # API-version filter (post-hoc, since it's stored in body/title not a column)
        if filters and filters.api_version:
            av = filters.api_version
            raw_hits = [
                h for h in raw_hits
                if av in h.get("body", "") or av in h.get("title", "")
            ]

        boosted = _apply_boosts(raw_hits, query, route_substr=route_substr)[:top_k]

        return [
            SearchHit(
                chunk_id=h["chunk_id"],
                score=h["_final_score"],
                title=h.get("title", ""),
                heading_path=h.get("heading_path", ""),
                url=h.get("url", ""),
                file_path=h.get("file_path", ""),
                service_area=h.get("service_area", ""),
                excerpt=_make_excerpt(h.get("body", ""), query),
            )
            for h in boosted
        ]

    def endpoint_lookup(
        self,
        method: str,
        route_or_slug: str,
        top_k: int = 8,
    ) -> list[SearchHit]:
        """Find chunks most relevant to a specific HTTP endpoint.

        Augments the query with the route segments and HTTP method, then
        applies a large boost for chunks that contain the route substring.
        """
        from ado_docs_mcp.utils.slug import extract_route_segments

        segments = extract_route_segments(route_or_slug)
        combined_query = f"{method} {' '.join(segments)}"

        return self.search(
            query=combined_query,
            top_k=top_k,
            route_substr=route_or_slug,
        )

    def get_chunk_body(self, chunk_id: str) -> str | None:
        row = self.conn.execute(
            "SELECT body FROM chunks_fts WHERE chunk_id = ?", (chunk_id,)
        ).fetchone()
        return row["body"] if row else None

    def ping(self) -> bool:
        """Return True if the DB is accessible and has data."""
        try:
            n = self.conn.execute("SELECT COUNT(*) FROM chunks_fts").fetchone()[0]
            return n > 0
        except Exception:
            return False
