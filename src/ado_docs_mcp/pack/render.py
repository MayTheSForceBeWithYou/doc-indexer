"""Context pack renderer.

Returns a Markdown string (not a file) for direct MCP tool output.
Enforces a strict max_total_chars budget, trimming from the bottom.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ado_docs_mcp.retrieval.models import SearchHit
from ado_docs_mcp.retrieval.sqlite_fts import FTSEngine


@dataclass
class IncludedChunk:
    chunk_id: str
    url: str
    heading_path: str


def _has_code(text: str) -> bool:
    return "```" in text


def render_pack(
    query: str,
    hits: list[SearchHit],
    engine: FTSEngine,
    max_chunks: int = 12,
    max_total_chars: int = 45000,
    examples_first: bool = True,
    include_endpoint_catalog: bool = True,
) -> tuple[str, list[IncludedChunk]]:
    """Render a context pack as Markdown.

    Returns (markdown_string, list_of_included_chunks).
    """
    # Fetch full chunk bodies
    chunks_with_body: list[tuple[SearchHit, str]] = []
    for hit in hits[:max_chunks]:
        body = engine.get_chunk_body(hit.chunk_id) or hit.excerpt
        chunks_with_body.append((hit, body))

    # Sort: code-containing chunks first (higher signal for API implementations)
    if examples_first:
        with_code = [(h, b) for h, b in chunks_with_body if _has_code(b)]
        without_code = [(h, b) for h, b in chunks_with_body if not _has_code(b)]
        chunks_with_body = with_code + without_code

    # Build sections within budget
    sections: list[str] = []
    included: list[IncludedChunk] = []
    total_chars = 0

    header = f"# Context Pack: {query}\n\n## High-signal references\n\n"
    total_chars += len(header)

    for i, (hit, body) in enumerate(chunks_with_body, start=1):
        meta_lines = [f"### [{i}] {hit.title}"]
        if hit.heading_path:
            meta_lines.append(f"> **{hit.heading_path}**")
        if hit.url:
            meta_lines.append(f"- url: {hit.url}")
        if hit.file_path:
            meta_lines.append(f"- file: `{hit.file_path}`")

        section_header = "\n".join(meta_lines)
        section = section_header + "\n\n" + body

        sep = "\n\n---\n\n" if sections else ""
        cost = len(sep) + len(section)

        if total_chars + cost > max_total_chars:
            # Try to trim the body to fit within budget
            budget = max_total_chars - total_chars - len(sep) - len(section_header) - 10
            if budget > 200:
                body = body[:budget].rstrip() + "\n\n*[truncated to fit context budget]*"
                section = section_header + "\n\n" + body
            else:
                break  # no room at all

        sections.append(section)
        included.append(IncludedChunk(chunk_id=hit.chunk_id, url=hit.url, heading_path=hit.heading_path))
        total_chars += len(sep) + len(section)

    # Optional endpoint catalog extracted from included chunks' bodies
    catalog_section = ""
    if include_endpoint_catalog and sections:
        candidate = _build_inline_catalog(chunks_with_body[: len(sections)])
        # Only include if it fits within budget
        if candidate and total_chars + len(candidate) + 8 <= max_total_chars:
            catalog_section = candidate

    parts: list[str] = [header + "\n\n---\n\n".join(sections)]
    if catalog_section:
        parts += ["\n\n---\n\n" + catalog_section]

    markdown = "".join(parts) + "\n"
    return markdown, included


def _build_inline_catalog(chunks: list[tuple[SearchHit, str]]) -> str:
    """Build a compact HTTP endpoint table from the included chunks."""
    _HTTP_RE = re.compile(
        r'\b(GET|POST|PUT|PATCH|DELETE)\s+(https?://[^\s\n`"\'<>]+)',
        re.IGNORECASE,
    )
    rows: list[tuple[str, str]] = []
    seen: set[str] = set()
    for _, body in chunks:
        for m in _HTTP_RE.finditer(body):
            method = m.group(1).upper()
            route = m.group(2).rstrip("?&")
            key = f"{method} {route}"
            if key not in seen:
                seen.add(key)
                rows.append((method, route))

    if not rows:
        return ""

    lines = ["## Endpoint Catalog\n", "| Method | Route |", "| --- | --- |"]
    for method, route in rows[:20]:
        lines.append(f"| `{method}` | `{route}` |")
    return "\n".join(lines) + "\n"
