"""Build and incremental-update pipeline."""
from __future__ import annotations

import json
import traceback
from pathlib import Path
from typing import Any

from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn

from doc_indexer.chunk import Chunk, chunk_document
from doc_indexer.config import Config
from doc_indexer.dedupe import deduplicate
from doc_indexer.normalize import normalize, parse_front_matter
from doc_indexer.parse import PageMeta, extract_page_meta
from doc_indexer.storage.jsonl import JSONLStore
from doc_indexer.storage.sqlite_fts import SQLiteFTS
from doc_indexer.utils.hashing import sha256_str
from doc_indexer.utils.io import ensure_dir, iter_markdown_files, read_text
from doc_indexer.utils.log import get_logger
from doc_indexer.utils.time import utc_now_iso

log = get_logger(__name__)


def _process_file(
    path: Path,
    cfg: Config,
    root: Path,
) -> tuple[PageMeta | None, list[Chunk], str | None]:
    """Parse, normalize, extract metadata and chunk a single file.

    Returns (page_meta, chunks, error_message).
    """
    try:
        raw = read_text(path)
        front_matter, body = parse_front_matter(raw)

        normalized_body = normalize(
            body,
            cfg.normalization,
            source_url=front_matter.get("source_url"),
            exclude_markdown_regexes=cfg.filters.exclude_markdown_regex,
        )

        page = extract_page_meta(
            file_path=path,
            front_matter=front_matter,
            content=normalized_body,
            cfg=cfg.metadata_extraction,
            root=root,
        )

        chunks = chunk_document(page.page_id, normalized_body, cfg.chunking)
        return page, chunks, None

    except Exception as exc:
        return None, [], f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"


def build(cfg: Config) -> dict[str, Any]:
    """Build the complete index from scratch."""
    input_root = cfg.input_dir
    if not input_root.is_absolute():
        input_root = Path.cwd() / input_root

    output_root = cfg.output_dir
    if not output_root.is_absolute():
        output_root = Path.cwd() / output_root

    for d in [cfg.manifest_dir, cfg.index_dir, cfg.packs_dir / "area", cfg.packs_dir / "query", cfg.reports_dir]:
        ensure_dir(output_root / d.relative_to(cfg.output_dir) if not d.is_absolute() else d)

    # Re-resolve derived paths against output_root
    manifest_dir = output_root / "manifest"
    index_dir = output_root / "index"
    reports_dir = output_root / "reports"
    db_path = index_dir / "docs.db"

    store = JSONLStore(manifest_dir)
    # Clear previous outputs
    for f in manifest_dir.glob("*.jsonl"):
        f.unlink(missing_ok=True)

    all_pages: list[PageMeta] = []
    all_chunks: list[Chunk] = []
    failures: list[dict] = []

    md_files = list(
        iter_markdown_files(
            input_root,
            include_regex=cfg.filters.include_path_regex,
            exclude_regex=cfg.filters.exclude_path_regex,
        )
    )

    log.info(f"Found {len(md_files)} Markdown files to process.")

    with Progress(
        TextColumn("[bold blue]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
    ) as progress:
        task = progress.add_task("Processing files", total=len(md_files))
        for path in md_files:
            page, chunks, err = _process_file(path, cfg, root=input_root)
            if err:
                log.warning(f"Failed: {path.name}: {err.splitlines()[0]}")
                failures.append({"file_path": str(path), "error": err})
            else:
                all_pages.append(page)
                all_chunks.extend(chunks)
            progress.advance(task)

    # Deduplication
    all_pages, dupes = deduplicate(all_pages, cfg.dedupe)

    # Write JSONL manifests
    store.write_pages(all_pages)
    store.write_chunks(all_chunks)
    if failures:
        from doc_indexer.utils.io import write_jsonl
        write_jsonl(manifest_dir / "failures.jsonl", failures)

    # Build SQLite index
    if db_path.exists():
        db_path.unlink()
    with SQLiteFTS(db_path) as db:
        page_by_id = {p.page_id: p for p in all_pages}
        log.info("Indexing pages and chunks into SQLite FTS5...")
        for page in all_pages:
            db.upsert_page(page)
        for chunk in all_chunks:
            page = page_by_id.get(chunk.page_id)
            if page:
                db.upsert_chunk(chunk, page)
        # Track processed files
        now = utc_now_iso()
        for page in all_pages:
            db.mark_processed(page.file_path, page.content_hash, page.page_id, now)
        db.conn.commit()

        stats_data = db.stats()

    # Write duplicates report
    if dupes:
        from doc_indexer.utils.io import write_jsonl
        write_jsonl(reports_dir / "duplicates.jsonl", [d.to_dict() for d in dupes])

    # Write stats
    stats = {
        **stats_data,
        "input_files": len(md_files),
        "failure_count": len(failures),
        "duplicate_count": len(dupes),
        "total_chunks": len(all_chunks),
        "built_at": utc_now_iso(),
    }
    (reports_dir / "stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")

    # Write coverage report
    _write_coverage(all_pages, reports_dir)

    log.info(
        f"Build complete: {stats['page_count']} pages, "
        f"{stats['chunk_count']} chunks, "
        f"{stats['duplicate_count']} duplicates."
    )
    return stats


def update(cfg: Config) -> dict[str, Any]:
    """Incremental update: reprocess only changed or new files."""
    input_root = cfg.input_dir
    if not input_root.is_absolute():
        input_root = Path.cwd() / input_root

    output_root = cfg.output_dir
    if not output_root.is_absolute():
        output_root = Path.cwd() / output_root

    db_path = output_root / "index" / "docs.db"

    if not db_path.exists():
        log.warning("No existing index found. Running full build instead.")
        return build(cfg)

    with SQLiteFTS(db_path) as db:
        processed = db.get_processed_files()  # {file_path: (hash, page_id)}

    md_files = list(
        iter_markdown_files(
            input_root,
            include_regex=cfg.filters.include_path_regex,
            exclude_regex=cfg.filters.exclude_path_regex,
        )
    )

    changed: list[Path] = []
    for path in md_files:
        raw = read_text(path)
        _, body = parse_front_matter(raw)
        current_hash = sha256_str(body)
        rel = str(path.relative_to(input_root))
        stored_hash, _ = processed.get(rel, (None, None))
        if stored_hash != current_hash:
            changed.append(path)

    log.info(f"{len(changed)} of {len(md_files)} files changed/new.")

    if not changed:
        log.info("Nothing to update.")
        return {}

    updated_pages: list[PageMeta] = []
    updated_chunks: list[Chunk] = []
    failures: list[dict] = []

    with SQLiteFTS(db_path) as db:
        now = utc_now_iso()
        for path in changed:
            rel = str(path.relative_to(input_root))
            # Remove stale entries
            _, old_page_id = processed.get(rel, (None, None))
            if old_page_id:
                db.delete_page(old_page_id)

            page, chunks, err = _process_file(path, cfg, root=input_root)
            if err:
                log.warning(f"Failed: {path.name}: {err.splitlines()[0]}")
                failures.append({"file_path": str(path), "error": err})
                continue

            db.upsert_page(page)
            for chunk in chunks:
                db.upsert_chunk(chunk, page)
            db.mark_processed(page.file_path, page.content_hash, page.page_id, now)
            updated_pages.append(page)
            updated_chunks.extend(chunks)

        db.conn.commit()
        stats_data = db.stats()

    # Rewrite JSONL (reload full set from DB)
    manifest_dir = output_root / "manifest"
    _rebuild_jsonl_from_db(db_path, manifest_dir)

    reports_dir = output_root / "reports"
    ensure_dir(reports_dir)
    stats = {
        **stats_data,
        "updated_files": len(changed),
        "failure_count": len(failures),
        "updated_at": utc_now_iso(),
    }
    (reports_dir / "stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    log.info(f"Update complete: {len(updated_pages)} pages, {len(updated_chunks)} chunks.")
    return stats


def _rebuild_jsonl_from_db(db_path: Path, manifest_dir: Path) -> None:
    """Reconstruct pages.jsonl and chunks.jsonl from the SQLite DB."""
    import sqlite3
    ensure_dir(manifest_dir)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    pages = [dict(r) for r in conn.execute("SELECT * FROM pages").fetchall()]
    chunks_raw = conn.execute(
        "SELECT chunk_id, page_id, heading_path, body FROM chunks_fts"
    ).fetchall()
    conn.close()

    from doc_indexer.utils.io import write_jsonl
    write_jsonl(manifest_dir / "pages.jsonl", pages)
    write_jsonl(
        manifest_dir / "chunks.jsonl",
        [
            {
                "chunk_id": r["chunk_id"],
                "page_id": r["page_id"],
                "heading_path": r["heading_path"],
                "text": r["body"],
                "char_count": len(r["body"] or ""),
                "content_hash": sha256_str(r["body"] or ""),
            }
            for r in chunks_raw
        ],
    )


def _write_coverage(pages: list[PageMeta], reports_dir: Path) -> None:
    """Write a coverage.md summary by service area."""
    from collections import Counter
    counts: Counter[str] = Counter(p.service_area for p in pages)
    lines = ["# Coverage Report\n", "| Service Area | Page Count |", "| --- | --- |"]
    for area, count in sorted(counts.items(), key=lambda x: -x[1]):
        lines.append(f"| {area} | {count} |")
    (reports_dir / "coverage.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
