"""Metadata extraction from normalized Markdown documents."""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from doc_indexer.config import MetadataExtractionConfig
from doc_indexer.utils.hashing import sha256_str

# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

_H1_RE = re.compile(r'^#\s+(.+)$', re.MULTILINE)

# Matches "GET https://dev.azure.com/..." possibly inside a code fence
_HTTP_ROUTE_RE = re.compile(
    r'\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(https?://[^\s\n`"\'<>]+)',
    re.IGNORECASE,
)

# api-version=7.2-preview.1  OR  "7.2-preview.1"  inside "API Version:" blocks
_API_VERSION_RE = re.compile(
    r'(?:api-version[=:\s]+|API Version[:\s]+|version[=\s]+)'
    r'([0-9]{4}-[0-9]{2}-[0-9]{2}(?:-preview(?:\.[0-9]+)?)?)',
    re.IGNORECASE,
)

# Known ADO service names extracted from filenames
_ADO_REST_SERVICES = {
    "account", "advancedsecurity", "audit", "build", "core", "dashboard",
    "distributedtask", "extensionmanagement", "favorite", "feed", "git",
    "graph", "hooks", "identities", "memberentitlement", "packaging",
    "policy", "processadmin", "processes", "release", "search",
    "servicehooks", "status", "symbol", "taskagent", "test", "tfvc",
    "tokenadmin", "wiki", "wit", "work",
}


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class PageMeta:
    page_id: str
    file_path: str           # relative to project root
    site: str
    source_url: str | None
    title: str
    service_area: str
    api_version: str | None
    http_methods: list[str]
    routes: list[str]
    tags: list[str]
    content_hash: str
    char_count: int
    fetched_at: str | None
    # Dedup fields (populated later)
    is_duplicate: bool = False
    canonical_page_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_id": self.page_id,
            "file_path": self.file_path,
            "site": self.site,
            "source_url": self.source_url,
            "title": self.title,
            "service_area": self.service_area,
            "api_version": self.api_version,
            "http_methods": self.http_methods,
            "routes": self.routes,
            "tags": self.tags,
            "content_hash": self.content_hash,
            "char_count": self.char_count,
            "fetched_at": self.fetched_at,
            "is_duplicate": self.is_duplicate,
            "canonical_page_id": self.canonical_page_id,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "PageMeta":
        return cls(
            page_id=d["page_id"],
            file_path=d["file_path"],
            site=d.get("site", ""),
            source_url=d.get("source_url"),
            title=d.get("title", ""),
            service_area=d.get("service_area", ""),
            api_version=d.get("api_version"),
            http_methods=d.get("http_methods", []),
            routes=d.get("routes", []),
            tags=d.get("tags", []),
            content_hash=d.get("content_hash", ""),
            char_count=d.get("char_count", 0),
            fetched_at=d.get("fetched_at"),
            is_duplicate=d.get("is_duplicate", False),
            canonical_page_id=d.get("canonical_page_id"),
        )


# ---------------------------------------------------------------------------
# Extraction helpers
# ---------------------------------------------------------------------------

def _extract_title(
    front_matter: dict[str, Any],
    content: str,
    title_sources: list[str],
) -> str:
    for src in title_sources:
        if src == "front_matter.title":
            raw = front_matter.get("title", "")
            if raw:
                # Strip trailing " | Microsoft Learn" etc.
                return re.sub(r'\s*\|\s*Microsoft Learn\s*$', '', str(raw), flags=re.IGNORECASE).strip()
        elif src == "h1":
            m = _H1_RE.search(content)
            if m:
                return m.group(1).strip()
    return "Untitled"


def _extract_source_url(front_matter: dict[str, Any], url_sources: list[str]) -> str | None:
    for src in url_sources:
        if src == "front_matter.source_url":
            url = front_matter.get("source_url")
            if url:
                return str(url)
    return None


def _infer_service_area(file_path: Path, front_matter: dict[str, Any]) -> str:
    site = front_matter.get("site", "")
    stem = file_path.stem  # filename without extension

    if site == "ado-rest":
        # Pattern: en-us-rest-api-azure-devops-{SERVICE}-...
        parts = stem.split("-")
        try:
            devops_idx = next(
                i for i, p in enumerate(parts) if p == "devops"
            )
            candidate = parts[devops_idx + 1] if devops_idx + 1 < len(parts) else ""
            if candidate in _ADO_REST_SERVICES:
                return candidate
            return candidate or site
        except StopIteration:
            pass

    if site == "ado-analytics":
        return "analytics"
    if site == "ado-extensions":
        return "extensions"
    if site == "microsoft-graph":
        return "graph"

    return site or "unknown"


def _extract_api_version(content: str) -> str | None:
    matches = _API_VERSION_RE.findall(content)
    return matches[0] if matches else None


def _extract_http_routes(content: str) -> tuple[list[str], list[str]]:
    methods, routes = [], []
    seen_routes: set[str] = set()
    for m in _HTTP_ROUTE_RE.finditer(content):
        method = m.group(1).upper()
        route = m.group(2).rstrip("?&")
        if route not in seen_routes:
            seen_routes.add(route)
            methods.append(method)
            routes.append(route)
    return methods, routes


def _infer_tags(file_path: Path, front_matter: dict[str, Any], service_area: str) -> list[str]:
    tags: set[str] = set()
    if service_area:
        tags.add(service_area)
    site = front_matter.get("site", "")
    if site:
        tags.add(site)
    # Add parts of the path as tags
    for part in file_path.parts[-3:-1]:
        tags.add(part)
    return sorted(tags)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_page_meta(
    file_path: Path,
    front_matter: dict[str, Any],
    content: str,
    cfg: MetadataExtractionConfig,
    root: Path | None = None,
) -> PageMeta:
    """Extract PageMeta from a parsed document."""
    title = _extract_title(front_matter, content, cfg.title_sources)
    source_url = _extract_source_url(front_matter, cfg.url_sources)
    service_area = _infer_service_area(file_path, front_matter) if cfg.infer_service_area else ""
    api_version = _extract_api_version(content) if cfg.infer_api_version else None

    http_methods: list[str] = []
    routes: list[str] = []
    if cfg.infer_http_method_and_route:
        http_methods, routes = _extract_http_routes(content)

    tags = _infer_tags(file_path, front_matter, service_area)
    content_hash = sha256_str(content)

    rel_path = str(file_path.relative_to(root)) if root else str(file_path)

    # Stable ID derived from file path
    page_id = sha256_str(rel_path)[:16]

    return PageMeta(
        page_id=page_id,
        file_path=rel_path,
        site=front_matter.get("site", ""),
        source_url=source_url,
        title=title,
        service_area=service_area,
        api_version=api_version,
        http_methods=http_methods,
        routes=routes,
        tags=tags,
        content_hash=content_hash,
        char_count=len(content),
        fetched_at=front_matter.get("fetched_at"),
    )
