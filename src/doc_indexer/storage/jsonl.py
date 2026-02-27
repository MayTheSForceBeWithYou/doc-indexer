"""JSONL-based persistent storage for pages and chunks."""
from __future__ import annotations

from pathlib import Path

from doc_indexer.chunk import Chunk
from doc_indexer.parse import PageMeta
from doc_indexer.utils.io import append_jsonl, ensure_dir, read_jsonl, write_jsonl


class JSONLStore:
    """Read/write pages.jsonl and chunks.jsonl under a manifest directory."""

    def __init__(self, manifest_dir: Path) -> None:
        self.manifest_dir = ensure_dir(manifest_dir)
        self.pages_path = manifest_dir / "pages.jsonl"
        self.chunks_path = manifest_dir / "chunks.jsonl"
        self.failures_path = manifest_dir / "failures.jsonl"

    # ------------------------------------------------------------------
    # Write helpers
    # ------------------------------------------------------------------

    def write_pages(self, pages: list[PageMeta]) -> None:
        write_jsonl(self.pages_path, [p.to_dict() for p in pages])

    def write_chunks(self, chunks: list[Chunk]) -> None:
        write_jsonl(self.chunks_path, [c.to_dict() for c in chunks])

    def append_page(self, page: PageMeta) -> None:
        append_jsonl(self.pages_path, page.to_dict())

    def append_chunk(self, chunk: Chunk) -> None:
        append_jsonl(self.chunks_path, chunk.to_dict())

    def record_failure(self, file_path: str, error: str) -> None:
        append_jsonl(self.failures_path, {"file_path": file_path, "error": error})

    # ------------------------------------------------------------------
    # Read helpers
    # ------------------------------------------------------------------

    def load_pages(self) -> list[PageMeta]:
        return [PageMeta.from_dict(d) for d in read_jsonl(self.pages_path)]

    def load_chunks(self) -> list[Chunk]:
        return [Chunk.from_dict(d) for d in read_jsonl(self.chunks_path)]

    def page_hashes(self) -> dict[str, str]:
        """Return {file_path: content_hash} for quick incremental checks."""
        return {d["file_path"]: d["content_hash"] for d in read_jsonl(self.pages_path)}
