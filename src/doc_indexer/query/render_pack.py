"""Context pack renderer: assemble top chunks into a paste-ready Markdown file."""
from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

from doc_indexer.config import PacksConfig
from doc_indexer.utils.io import ensure_dir
from doc_indexer.utils.time import timestamp_slug
from doc_indexer.utils.urls import slugify


def _endpoint_catalog(hits: list[dict[str, Any]]) -> str:
    """Build a compact table of HTTP endpoints found in the hit set."""
    rows: list[tuple[str, str]] = []
    seen: set[str] = set()
    for hit in hits:
        # Routes are stored on the page; not directly in chunk hits.
        # We surface them if they appear in the body text.
        import re
        for m in re.finditer(
            r'\b(GET|POST|PUT|PATCH|DELETE)\s+(https?://[^\s\n`"\'<>]+)',
            hit.get("body", ""),
            re.IGNORECASE,
        ):
            key = f"{m.group(1).upper()} {m.group(2)}"
            if key not in seen:
                seen.add(key)
                rows.append((m.group(1).upper(), m.group(2).rstrip("?")))
    if not rows:
        return ""
    lines = ["## Endpoint Catalog\n", "| Method | Route |", "| --- | --- |"]
    for method, route in rows[:20]:  # cap at 20 rows
        lines.append(f"| `{method}` | `{route}` |")
    return "\n".join(lines) + "\n"


def render_pack(
    query: str,
    hits: list[dict[str, Any]],
    cfg: PacksConfig,
    out_dir: Path,
) -> Path:
    """Write a context pack Markdown file and return its path.

    The file is optimised for pasting into Claude / Cursor:
    - Short task framing section
    - Numbered chunks with title, heading path, source URL, file path
    - Chunk content with code fences preserved
    - Strict char budget enforced from the bottom
    """
    ensure_dir(out_dir)
    slug = slugify(query)
    ts = timestamp_slug()
    out_path = out_dir / f"{ts}__{slug}.md"

    # Optionally sort examples-first (chunks whose body contains a code fence)
    if cfg.include_examples_first:
        has_code = [h for h in hits if "```" in h.get("body", "")]
        no_code = [h for h in hits if "```" not in h.get("body", "")]
        hits = has_code + no_code

    hits = hits[: cfg.max_chunks]

    sections: list[str] = []
    total_chars = 0

    for i, hit in enumerate(hits, start=1):
        title = hit.get("title", "Untitled")
        heading = hit.get("heading_path", "")
        url = hit.get("url", "")
        fpath = hit.get("file_path", "")
        body = hit.get("body", "")

        header_lines = [
            f"### [{i}] {title}",
        ]
        if heading:
            header_lines.append(f"> **{heading}**")
        if url:
            header_lines.append(f"- url: {url}")
        if fpath:
            header_lines.append(f"- file: `{fpath}`")

        section = "\n".join(header_lines) + "\n\n" + body
        section_chars = len(section)

        if total_chars + section_chars > cfg.max_total_chars:
            # Trim body to fit within budget
            budget = cfg.max_total_chars - total_chars - len("\n".join(header_lines)) - 10
            if budget > 200:
                body = body[:budget] + "\n\n*[truncated to fit context budget]*"
                section = "\n".join(header_lines) + "\n\n" + body
            else:
                break  # no room for even a trimmed section

        sections.append(section)
        total_chars += len(section) + 4  # +4 for separators

    # Build endpoint catalog
    catalog = ""
    if cfg.include_endpoint_catalog:
        catalog = _endpoint_catalog(hits)

    parts = [
        f"# Context Pack: {query}",
        "",
        "## High-signal references",
        "",
        "\n\n---\n\n".join(sections),
    ]
    if catalog:
        parts += ["", "---", "", catalog]

    content = "\n".join(parts) + "\n"
    out_path.write_text(content, encoding="utf-8")
    return out_path
