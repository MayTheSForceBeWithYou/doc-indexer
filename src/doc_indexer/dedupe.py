"""Deduplication: exact (SHA-256) and near-duplicate (SimHash) detection."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from doc_indexer.config import DedupeConfig
from doc_indexer.parse import PageMeta
from doc_indexer.utils.hashing import hamming_distance, simhash


@dataclass
class DuplicateRecord:
    duplicate_page_id: str
    canonical_page_id: str
    method: str   # "content_hash" | "simhash"
    distance: int  # 0 for exact, Hamming distance for near-dupe

    def to_dict(self) -> dict[str, Any]:
        return {
            "duplicate_page_id": self.duplicate_page_id,
            "canonical_page_id": self.canonical_page_id,
            "method": self.method,
            "distance": self.distance,
        }


def deduplicate(pages: list[PageMeta], cfg: DedupeConfig) -> tuple[list[PageMeta], list[DuplicateRecord]]:
    """Mark duplicate pages and return (updated_pages, duplicate_records).

    Canonical instance: the first page seen with a given hash (sorted by file_path
    for determinism).
    """
    # Sort for deterministic canonical selection
    sorted_pages = sorted(pages, key=lambda p: p.file_path)

    duplicates: list[DuplicateRecord] = []
    hash_to_canonical: dict[str, str] = {}   # content_hash → page_id

    for page in sorted_pages:
        existing = hash_to_canonical.get(page.content_hash)
        if existing:
            page.is_duplicate = True
            page.canonical_page_id = existing
            duplicates.append(
                DuplicateRecord(
                    duplicate_page_id=page.page_id,
                    canonical_page_id=existing,
                    method="content_hash",
                    distance=0,
                )
            )
        else:
            hash_to_canonical[page.content_hash] = page.page_id

    if cfg.near_dupe and cfg.method == "simhash":
        _find_near_dupes(sorted_pages, duplicates, cfg.simhash_threshold)

    return sorted_pages, duplicates


def _find_near_dupes(
    pages: list[PageMeta],
    existing_dupes: list[DuplicateRecord],
    threshold: int,
) -> None:
    """Detect near-duplicates via SimHash and append to existing_dupes in-place."""
    duplicate_ids = {d.duplicate_page_id for d in existing_dupes}
    candidates = [p for p in pages if not p.is_duplicate]

    # Compute simhashes for all non-duplicate pages
    fingerprints: list[tuple[PageMeta, int]] = []
    for page in candidates:
        fp = simhash(f"{page.title} {page.content_hash}")
        fingerprints.append((page, fp))

    # O(n²) comparison — acceptable for thousands of docs
    seen: set[str] = set()
    for i, (page_a, fp_a) in enumerate(fingerprints):
        if page_a.page_id in seen:
            continue
        for page_b, fp_b in fingerprints[i + 1 :]:
            if page_b.page_id in seen:
                continue
            dist = hamming_distance(fp_a, fp_b)
            if dist <= threshold:
                # page_a is canonical (comes first in sorted order)
                page_b.is_duplicate = True
                page_b.canonical_page_id = page_a.page_id
                seen.add(page_b.page_id)
                existing_dupes.append(
                    DuplicateRecord(
                        duplicate_page_id=page_b.page_id,
                        canonical_page_id=page_a.page_id,
                        method="simhash",
                        distance=dist,
                    )
                )
