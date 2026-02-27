"""Endpoint catalog builder and loader.

Reads pages.jsonl (which already has http_methods + routes extracted)
and aggregates into a catalog keyed by service_area.

Cached at docs_prepped/index/catalog.json; rebuilt only when stale.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ado_docs_mcp.utils.log import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

CatalogEntry = dict[str, Any]   # method, route, api_version, title, url, page_id
Catalog = dict[str, list[CatalogEntry]]   # service_area → [entries]


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def build_catalog(pages_jsonl: Path) -> Catalog:
    """Parse pages.jsonl and build the endpoint catalog."""
    catalog: Catalog = {}
    n_pages = n_entries = 0

    with open(pages_jsonl, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            page = json.loads(line)
            n_pages += 1

            if page.get("is_duplicate"):
                continue

            area = page.get("service_area", "unknown")
            methods: list[str] = page.get("http_methods", [])
            routes: list[str] = page.get("routes", [])

            if not methods:
                continue

            entries = catalog.setdefault(area, [])
            for method, route in zip(methods, routes):
                entries.append(
                    {
                        "method": method,
                        "route": route,
                        "api_version": page.get("api_version"),
                        "title": page.get("title", ""),
                        "url": page.get("source_url", ""),
                        "page_id": page.get("page_id", ""),
                    }
                )
                n_entries += 1

    log.info(f"Catalog built: {n_entries} endpoints across {len(catalog)} service areas from {n_pages} pages.")
    return catalog


def save_catalog(catalog: Catalog, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info(f"Catalog saved to {path}")


def load_catalog(path: Path) -> Catalog:
    if not path.exists():
        raise FileNotFoundError(f"catalog.json not found at {path}. Call ensure_catalog() first.")
    return json.loads(path.read_text(encoding="utf-8"))


def ensure_catalog(pages_jsonl: Path, catalog_path: Path, force: bool = False) -> Catalog:
    """Load cached catalog or rebuild if stale/missing."""
    if not force and catalog_path.exists():
        # Rebuild if pages.jsonl is newer than catalog.json
        if pages_jsonl.stat().st_mtime <= catalog_path.stat().st_mtime:
            log.info("Loading cached catalog from disk.")
            return load_catalog(catalog_path)

    log.info("Rebuilding endpoint catalog from pages.jsonl …")
    catalog = build_catalog(pages_jsonl)
    save_catalog(catalog, catalog_path)
    return catalog


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def render_area_catalog(catalog: Catalog, service_area: str) -> str:
    """Render a compact Markdown endpoint list for a service area."""
    # Case-insensitive lookup
    key = next((k for k in catalog if k.lower() == service_area.lower()), None)

    if key is None:
        available = sorted(catalog.keys())
        return (
            f"# Endpoint Catalog: {service_area}\n\n"
            f"No catalog data found for service area **{service_area}**.\n\n"
            f"Available areas: {', '.join(available)}\n"
        )

    entries = catalog[key]
    lines = [
        f"# Endpoint Catalog: {key}",
        "",
        f"*{len(entries)} endpoint(s)*",
        "",
        "| Method | Route | API Version | Title |",
        "| --- | --- | --- | --- |",
    ]
    for e in sorted(entries, key=lambda x: (x.get("method", ""), x.get("route", ""))):
        method = e.get("method", "")
        route = e.get("route", "")
        api_ver = e.get("api_version") or ""
        title = e.get("title", "")
        url = e.get("url", "")
        # Truncate long routes for readability
        short_route = route[:90] + "…" if len(route) > 90 else route
        title_link = f"[{title}]({url})" if url else title
        lines.append(f"| `{method}` | `{short_route}` | {api_ver} | {title_link} |")

    return "\n".join(lines) + "\n"


def list_service_areas(catalog: Catalog) -> list[str]:
    return sorted(catalog.keys())
