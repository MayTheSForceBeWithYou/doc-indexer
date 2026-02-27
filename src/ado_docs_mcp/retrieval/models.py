"""Data models for retrieval results."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SearchFilters:
    service_area: str | None = None
    api_version: str | None = None


@dataclass
class SearchHit:
    chunk_id: str
    score: float
    title: str
    heading_path: str
    url: str
    file_path: str
    service_area: str
    excerpt: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "score": round(self.score, 4),
            "title": self.title,
            "heading_path": self.heading_path,
            "url": self.url,
            "file_path": self.file_path,
            "service_area": self.service_area,
            "excerpt": self.excerpt,
        }
