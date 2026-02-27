"""SQLite FTS5 index for fast keyword search."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from doc_indexer.chunk import Chunk
from doc_indexer.parse import PageMeta
from doc_indexer.utils.io import ensure_dir

_SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous  = NORMAL;

CREATE TABLE IF NOT EXISTS pages (
    page_id          TEXT PRIMARY KEY,
    file_path        TEXT NOT NULL,
    site             TEXT,
    source_url       TEXT,
    title            TEXT,
    service_area     TEXT,
    api_version      TEXT,
    http_methods     TEXT,   -- JSON array
    routes           TEXT,   -- JSON array
    tags             TEXT,   -- JSON array
    content_hash     TEXT,
    char_count       INTEGER,
    fetched_at       TEXT,
    is_duplicate     INTEGER DEFAULT 0,
    canonical_page_id TEXT
);

-- FTS5 table: stores chunk content + metadata inline.
-- body holds the full Markdown text; title/service_area/headings are searchable fields.
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    chunk_id     UNINDEXED,
    page_id      UNINDEXED,
    heading_path UNINDEXED,
    file_path    UNINDEXED,
    url          UNINDEXED,
    title,
    service_area,
    headings,
    body,
    tokenize = 'porter unicode61'
);

-- Track processed files for incremental update.
CREATE TABLE IF NOT EXISTS processed_files (
    file_path    TEXT PRIMARY KEY,
    file_hash    TEXT NOT NULL,
    page_id      TEXT NOT NULL,
    processed_at TEXT NOT NULL
);
"""


class SQLiteFTS:
    """Wrapper around a SQLite database with FTS5 support."""

    def __init__(self, db_path: Path) -> None:
        ensure_dir(db_path.parent)
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------

    def connect(self) -> None:
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> "SQLiteFTS":
        self.connect()
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("Not connected. Use connect() or context manager.")
        return self._conn

    # ------------------------------------------------------------------
    # Write operations
    # ------------------------------------------------------------------

    def upsert_page(self, page: PageMeta) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO pages
                (page_id, file_path, site, source_url, title, service_area,
                 api_version, http_methods, routes, tags, content_hash,
                 char_count, fetched_at, is_duplicate, canonical_page_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                page.page_id,
                page.file_path,
                page.site,
                page.source_url,
                page.title,
                page.service_area,
                page.api_version,
                json.dumps(page.http_methods),
                json.dumps(page.routes),
                json.dumps(page.tags),
                page.content_hash,
                page.char_count,
                page.fetched_at,
                int(page.is_duplicate),
                page.canonical_page_id,
            ),
        )

    def upsert_chunk(self, chunk: Chunk, page: PageMeta) -> None:
        # FTS5 INSERT OR REPLACE is not supported directly;
        # delete existing then insert.
        self.conn.execute(
            "DELETE FROM chunks_fts WHERE chunk_id = ?", (chunk.chunk_id,)
        )
        self.conn.execute(
            """
            INSERT INTO chunks_fts
                (chunk_id, page_id, heading_path, file_path, url,
                 title, service_area, headings, body)
            VALUES (?,?,?,?,?,?,?,?,?)
            """,
            (
                chunk.chunk_id,
                chunk.page_id,
                chunk.heading_path,
                page.file_path,
                page.source_url or "",
                page.title,
                page.service_area,
                chunk.heading_path,   # duplicate for indexed search
                chunk.text,
            ),
        )

    def bulk_upsert(self, pages: list[PageMeta], chunks: list[Chunk]) -> None:
        """Batch upsert all pages and chunks, then commit once."""
        page_by_id = {p.page_id: p for p in pages}
        for page in pages:
            self.upsert_page(page)
        for chunk in chunks:
            page = page_by_id.get(chunk.page_id)
            if page:
                self.upsert_chunk(chunk, page)
        self.conn.commit()

    def delete_page(self, page_id: str) -> None:
        """Remove a page and all its chunks (for incremental update)."""
        self.conn.execute("DELETE FROM pages WHERE page_id = ?", (page_id,))
        self.conn.execute("DELETE FROM chunks_fts WHERE page_id = ?", (page_id,))
        self.conn.commit()

    def mark_processed(self, file_path: str, file_hash: str, page_id: str, processed_at: str) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO processed_files (file_path, file_hash, page_id, processed_at)
            VALUES (?,?,?,?)
            """,
            (file_path, file_hash, page_id, processed_at),
        )

    # ------------------------------------------------------------------
    # Read / search operations
    # ------------------------------------------------------------------

    def search(self, query: str, top_k: int = 10, service_area: str | None = None) -> list[dict[str, Any]]:
        """Full-text search returning ranked chunk dicts.

        FTS5 bm25() returns negative values; ORDER BY rank ASC = best first.
        """
        if service_area:
            sql = """
                SELECT chunk_id, page_id, heading_path, file_path, url,
                       title, service_area, body,
                       bm25(chunks_fts) AS score
                FROM chunks_fts
                WHERE chunks_fts MATCH ?
                  AND service_area = ?
                ORDER BY score
                LIMIT ?
            """
            rows = self.conn.execute(sql, (query, service_area, top_k)).fetchall()
        else:
            sql = """
                SELECT chunk_id, page_id, heading_path, file_path, url,
                       title, service_area, body,
                       bm25(chunks_fts) AS score
                FROM chunks_fts
                WHERE chunks_fts MATCH ?
                ORDER BY score
                LIMIT ?
            """
            rows = self.conn.execute(sql, (query, top_k)).fetchall()

        return [dict(r) for r in rows]

    def get_chunk(self, chunk_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM chunks_fts WHERE chunk_id = ?", (chunk_id,)
        ).fetchone()
        return dict(row) if row else None

    def get_page(self, page_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM pages WHERE page_id = ?", (page_id,)
        ).fetchone()
        return dict(row) if row else None

    def get_processed_files(self) -> dict[str, tuple[str, str]]:
        """Return {file_path: (file_hash, page_id)} for all processed files."""
        rows = self.conn.execute(
            "SELECT file_path, file_hash, page_id FROM processed_files"
        ).fetchall()
        return {r["file_path"]: (r["file_hash"], r["page_id"]) for r in rows}

    def stats(self) -> dict[str, Any]:
        page_count = self.conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
        chunk_count = self.conn.execute(
            "SELECT COUNT(*) FROM chunks_fts"
        ).fetchone()[0]
        dupe_count = self.conn.execute(
            "SELECT COUNT(*) FROM pages WHERE is_duplicate = 1"
        ).fetchone()[0]
        service_areas = self.conn.execute(
            "SELECT service_area, COUNT(*) AS n FROM pages GROUP BY service_area ORDER BY n DESC"
        ).fetchall()
        return {
            "page_count": page_count,
            "chunk_count": chunk_count,
            "duplicate_page_count": dupe_count,
            "service_areas": [dict(r) for r in service_areas],
        }
