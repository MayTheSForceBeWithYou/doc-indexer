"""Heading-aware, code-block-safe Markdown chunker."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from doc_indexer.config import ChunkingConfig
from doc_indexer.utils.hashing import sha256_str

_HEADING_RE = re.compile(r'^(#{1,6})\s+(.+)$')

# A code fence opens/closes on a line that starts with ``` or ~~~
# (possibly preceded by spaces, and optionally with a language spec)
_FENCE_OPEN_RE = re.compile(r'^(\s{0,3})(```+|~~~+)')


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class Chunk:
    chunk_id: str
    page_id: str
    heading_path: str    # e.g., "Get Work Item > URI Parameters"
    text: str            # Markdown content (may include overlap prefix)
    char_count: int
    content_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "page_id": self.page_id,
            "heading_path": self.heading_path,
            "text": self.text,
            "char_count": self.char_count,
            "content_hash": self.content_hash,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Chunk":
        return cls(
            chunk_id=d["chunk_id"],
            page_id=d["page_id"],
            heading_path=d.get("heading_path", ""),
            text=d.get("text", ""),
            char_count=d.get("char_count", 0),
            content_hash=d.get("content_hash", ""),
        )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _make_chunk(page_id: str, heading_path: str, text: str, index: int) -> Chunk:
    text = text.strip()
    return Chunk(
        chunk_id=f"{page_id}_c{index:04d}",
        page_id=page_id,
        heading_path=heading_path,
        text=text,
        char_count=len(text),
        content_hash=sha256_str(text),
    )


def _detect_fence_change(line: str, in_fence: bool, fence_marker: str | None) -> tuple[bool, str | None]:
    """Update code-fence tracking state given a line.

    Returns (new_in_fence, new_fence_marker).
    """
    m = _FENCE_OPEN_RE.match(line)
    if not m:
        return in_fence, fence_marker

    marker = m.group(2)
    if not in_fence:
        # Opening a new fence
        return True, marker[:3]  # normalise ``` and ~~~
    elif fence_marker and line.strip().startswith(fence_marker):
        # Closing the current fence
        return False, None
    return in_fence, fence_marker


def _merge_small_chunks(chunks: list[Chunk], min_chars: int) -> list[Chunk]:
    """Merge chunks that are below min_chars into their neighbour."""
    if not chunks:
        return chunks

    merged = [chunks[0]]
    for chunk in chunks[1:]:
        prev = merged[-1]
        if len(prev.text) < min_chars or len(chunk.text) < min_chars:
            # Merge current into previous, keeping previous heading path
            combined = prev.text + "\n\n" + chunk.text
            merged[-1] = _make_chunk(prev.page_id, prev.heading_path, combined, 0)
        else:
            merged.append(chunk)

    return merged


def _apply_overlap(chunks: list[Chunk], overlap_chars: int) -> list[Chunk]:
    """Prepend a suffix of the previous chunk's text to each subsequent chunk."""
    result: list[Chunk] = []
    for i, chunk in enumerate(chunks):
        if i == 0:
            result.append(chunk)
        else:
            prev_text = result[i - 1].text
            suffix = prev_text[-overlap_chars:] if len(prev_text) > overlap_chars else prev_text
            new_text = suffix.strip() + "\n\n" + chunk.text
            result.append(
                Chunk(
                    chunk_id=chunk.chunk_id,
                    page_id=chunk.page_id,
                    heading_path=chunk.heading_path,
                    text=new_text.strip(),
                    char_count=len(new_text.strip()),
                    content_hash=sha256_str(new_text.strip()),
                )
            )
    return result


def _reassign_ids(page_id: str, chunks: list[Chunk]) -> list[Chunk]:
    """Give chunks sequential IDs after merging/reordering."""
    result = []
    for i, c in enumerate(chunks):
        text = c.text.strip()
        result.append(
            Chunk(
                chunk_id=f"{page_id}_c{i:04d}",
                page_id=c.page_id,
                heading_path=c.heading_path,
                text=text,
                char_count=len(text),
                content_hash=sha256_str(text),
            )
        )
    return result


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def chunk_document(page_id: str, content: str, cfg: ChunkingConfig) -> list[Chunk]:
    """Split *content* into retrieval-friendly chunks.

    Strategy:
    - Split at heading boundaries (not inside code fences).
    - Force-split if a chunk exceeds max_chars (again, fence-safe).
    - Merge chunks that are too small with the previous chunk.
    - Apply sliding overlap between adjacent chunks.
    """
    lines = content.split("\n")

    chunks: list[Chunk] = []
    current_lines: list[str] = []
    heading_stack: list[tuple[int, str]] = []   # (level, title)
    in_fence = False
    fence_marker: str | None = None

    def heading_path() -> str:
        return " > ".join(t for _, t in heading_stack)

    def flush(force_heading_path: str | None = None) -> None:
        nonlocal current_lines
        text = "\n".join(current_lines).strip()
        if text:
            path = force_heading_path if force_heading_path is not None else heading_path()
            chunks.append(_make_chunk(page_id, path, text, len(chunks)))
        current_lines = []

    for line in lines:
        # Update fence state BEFORE checking headings
        in_fence, fence_marker = _detect_fence_change(line, in_fence, fence_marker)

        m = _HEADING_RE.match(line) if not in_fence else None

        if m:
            level = len(m.group(1))
            title = m.group(2).strip()

            current_text = "\n".join(current_lines).strip()
            # Only flush if the current chunk has enough content to stand alone
            if current_text and len(current_text) >= cfg.min_chars:
                flush()
            # else: keep accumulating (let merge handle it later)

            # Update heading stack
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, title))

        current_lines.append(line)

        # Force-flush if we've exceeded max_chars and we're not inside a fence
        if not in_fence:
            current_text = "\n".join(current_lines)
            if len(current_text) > cfg.max_chars:
                flush()

    # Flush any remaining content
    flush()

    if not chunks:
        return []

    # Post-process
    chunks = _merge_small_chunks(chunks, cfg.min_chars)

    if cfg.overlap_chars > 0:
        chunks = _apply_overlap(chunks, cfg.overlap_chars)

    return _reassign_ids(page_id, chunks)
