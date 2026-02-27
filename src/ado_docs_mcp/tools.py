"""MCP tool handler implementations.

Each function corresponds to one MCP tool. They are thin wrappers that
delegate to the retrieval, pack, and catalog modules. The global
`_engine` and `_catalog` are initialized in server.py lifespan.
"""
from __future__ import annotations

from typing import Any

from ado_docs_mcp.retrieval.models import SearchFilters

# These are set by server.py before any tool call
_engine = None   # FTSEngine
_catalog = None  # dict[str, list]
_cfg = None      # Config


def _get_engine():
    if _engine is None:
        raise RuntimeError("FTS engine not initialized. Is the server running?")
    return _engine


def _get_catalog():
    if _catalog is None:
        raise RuntimeError("Catalog not initialized.")
    return _catalog


# ---------------------------------------------------------------------------
# search
# ---------------------------------------------------------------------------

def tool_search(
    query: str,
    top_k: int = 8,
    service_area: str | None = None,
    api_version: str | None = None,
) -> dict[str, Any]:
    """Search the ADO docs index by keyword query.

    Returns ranked chunks with citations (url, file path, heading path)
    and a short excerpt around the first matching term.
    """
    engine = _get_engine()
    filters = SearchFilters(service_area=service_area, api_version=api_version)
    hits = engine.search(query=query, top_k=top_k, filters=filters)
    return {"results": [h.to_dict() for h in hits]}


# ---------------------------------------------------------------------------
# pack
# ---------------------------------------------------------------------------

def tool_pack(
    query: str,
    top_k: int = 12,
    max_total_chars: int = 45000,
    service_area: str | None = None,
    api_version: str | None = None,
) -> dict[str, Any]:
    """Retrieve top chunks and render a paste-ready Markdown context pack.

    The pack includes citations, HTTP endpoint tables, and respects a
    strict character budget so it fits within an AI context window.
    """
    from ado_docs_mcp.pack.render import render_pack

    engine = _get_engine()
    filters = SearchFilters(service_area=service_area, api_version=api_version)
    hits = engine.search(query=query, top_k=top_k, filters=filters)

    markdown, included = render_pack(
        query=query,
        hits=hits,
        engine=engine,
        max_chunks=top_k,
        max_total_chars=max_total_chars,
    )

    return {
        "markdown": markdown,
        "included_chunks": [
            {"chunk_id": c.chunk_id, "url": c.url, "heading_path": c.heading_path}
            for c in included
        ],
        "char_count": len(markdown),
    }


# ---------------------------------------------------------------------------
# endpoint lookup
# ---------------------------------------------------------------------------

def tool_endpoint(
    route_or_slug: str,
    method: str = "GET",
    top_k: int = 8,
) -> dict[str, Any]:
    """Find documentation chunks most relevant to a specific HTTP endpoint.

    Augments the search with route path segments and applies an exact-match
    boost for chunks that contain the route as a substring.
    """
    engine = _get_engine()
    hits = engine.endpoint_lookup(method=method, route_or_slug=route_or_slug, top_k=top_k)
    return {"results": [h.to_dict() for h in hits]}


# ---------------------------------------------------------------------------
# catalog
# ---------------------------------------------------------------------------

def tool_catalog(service_area: str) -> dict[str, Any]:
    """Return a compact Markdown endpoint catalog for a service area.

    Lists all known HTTP methods, routes, and API versions for the area.
    Useful for getting a quick overview before diving into specific endpoints.
    """
    from ado_docs_mcp.catalog.build import list_service_areas, render_area_catalog

    catalog = _get_catalog()
    markdown = render_area_catalog(catalog, service_area)
    areas = list_service_areas(catalog)
    return {"markdown": markdown, "available_areas": areas}
