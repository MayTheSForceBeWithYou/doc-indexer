"""MCP server entrypoint for ado-docs-mcp.

Run:
    python -m ado_docs_mcp.server [--corpus-dir PATH] [--log-level LEVEL]
    ADO_DOCS_CORPUS_DIR=/path/to/docs_prepped python -m ado_docs_mcp.server
"""
from __future__ import annotations

import argparse
import sys
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from mcp.server.fastmcp import FastMCP

import ado_docs_mcp.tools as _tools
from ado_docs_mcp.config import Config
from ado_docs_mcp.utils.log import get_logger, setup_logging

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# FastMCP instance (module-level so decorators work at import time)
# ---------------------------------------------------------------------------

mcp = FastMCP(
    name="ado-docs-mcp",
    instructions=(
        "Local retrieval server for Azure DevOps REST API documentation. "
        "Use ado_docs_search to find relevant documentation chunks, "
        "ado_docs_pack to get a ready-to-use context pack, "
        "ado_docs_endpoint to look up a specific HTTP endpoint, and "
        "ado_docs_catalog to browse endpoints by service area."
    ),
)


# ---------------------------------------------------------------------------
# Tool registrations
# ---------------------------------------------------------------------------

@mcp.tool(
    name="ado_docs.search",
    description=(
        "Search the Azure DevOps API documentation by keyword query. "
        "Returns ranked chunks with title, heading path, source URL, file path, and excerpt. "
        "Use filters to narrow results by service area (e.g. 'git', 'wit', 'build') "
        "or API version (e.g. '7.2')."
    ),
)
def ado_docs_search(
    query: str,
    top_k: int = 8,
    service_area: str | None = None,
    api_version: str | None = None,
) -> dict[str, Any]:
    """Search ADO API docs.

    Args:
        query: Free-text search query (e.g. "continuation token work items").
        top_k: Maximum number of results to return (default 8, max 20).
        service_area: Optional filter: git | wit | build | graph | pipelines | etc.
        api_version: Optional filter: e.g. "7.2" or "7.2-preview".
    """
    return _tools.tool_search(query=query, top_k=min(top_k, 20), service_area=service_area, api_version=api_version)


@mcp.tool(
    name="ado_docs.pack",
    description=(
        "Retrieve top documentation chunks and render a paste-ready Markdown context pack. "
        "The pack includes citations (URL, file, heading path), code examples, "
        "and an endpoint table. Enforces a strict character budget. "
        "Ideal for priming an AI session with the right API documentation."
    ),
)
def ado_docs_pack(
    query: str,
    top_k: int = 12,
    max_total_chars: int = 45000,
    service_area: str | None = None,
    api_version: str | None = None,
) -> dict[str, Any]:
    """Generate a Markdown context pack.

    Args:
        query: Task description or search terms.
        top_k: Maximum chunks to include (default 12).
        max_total_chars: Hard character budget for the pack (default 45000).
        service_area: Optional service area filter.
        api_version: Optional API version filter.
    """
    return _tools.tool_pack(
        query=query,
        top_k=min(top_k, 20),
        max_total_chars=max_total_chars,
        service_area=service_area,
        api_version=api_version,
    )


@mcp.tool(
    name="ado_docs.endpoint",
    description=(
        "Look up documentation for a specific HTTP endpoint by method and route. "
        "Returns the most relevant chunks, biased toward pages that contain "
        "the exact route substring. Useful when you know the /_apis/ path."
    ),
)
def ado_docs_endpoint(
    route_or_slug: str,
    method: str = "GET",
    top_k: int = 8,
) -> dict[str, Any]:
    """Find docs for a specific endpoint.

    Args:
        route_or_slug: The API route or slug, e.g. "/_apis/wit/workitems/{id}" or "workitems".
        method: HTTP method: GET | POST | PUT | PATCH | DELETE (default GET).
        top_k: Maximum results (default 8).
    """
    return _tools.tool_endpoint(route_or_slug=route_or_slug, method=method.upper(), top_k=min(top_k, 20))


@mcp.tool(
    name="ado_docs.catalog",
    description=(
        "Return a compact Markdown table of all known HTTP endpoints for a service area. "
        "Lists method, route, API version, and title for each endpoint. "
        "Use this to get an overview before searching for specific behavior. "
        "Available areas include: git, wit, build, graph, release, pipelines, hooks, etc."
    ),
)
def ado_docs_catalog(service_area: str) -> dict[str, Any]:
    """Browse endpoints by service area.

    Args:
        service_area: The ADO service area name, e.g. "git", "wit", "build", "graph".
    """
    return _tools.tool_catalog(service_area=service_area)


# ---------------------------------------------------------------------------
# Startup / healthcheck helpers
# ---------------------------------------------------------------------------

def _init_globals(cfg: Config) -> None:
    """Initialize the module-level engine and catalog used by tool handlers."""
    from ado_docs_mcp.catalog.build import ensure_catalog
    from ado_docs_mcp.retrieval.sqlite_fts import FTSEngine

    engine = FTSEngine(cfg.db_path)
    engine.connect()

    catalog = ensure_catalog(cfg.pages_jsonl, cfg.catalog_json)

    _tools._engine = engine
    _tools._catalog = catalog
    _tools._cfg = cfg
    log.info("ado-docs-mcp ready.")


def _run_healthcheck(cfg: Config) -> int:
    """Run a known query; return 0 on success, 1 on failure."""
    from ado_docs_mcp.retrieval.sqlite_fts import FTSEngine

    try:
        engine = FTSEngine(cfg.db_path)
        engine.connect()
        hits = engine.search("work items list", top_k=1)
        engine.close()
        if hits:
            print("OK: healthcheck passed", file=sys.stderr)
            return 0
        print("FAIL: no results returned", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------

def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ado-docs-mcp",
        description="MCP server for local ADO API documentation retrieval.",
    )
    parser.add_argument(
        "--corpus-dir",
        default=None,
        metavar="PATH",
        help="Path to docs_prepped/ directory (overrides ADO_DOCS_CORPUS_DIR env var).",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging verbosity (default: INFO).",
    )
    parser.add_argument(
        "--warm-cache",
        action="store_true",
        help="Pre-load DB and catalog at startup before accepting connections.",
    )
    parser.add_argument(
        "--healthcheck",
        action="store_true",
        help="Run a test query against the index and exit 0/1.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    setup_logging(args.log_level)

    cfg = Config(corpus_dir=args.corpus_dir)
    try:
        cfg.validate()
    except FileNotFoundError as exc:
        log.error(str(exc))
        sys.exit(1)

    if args.healthcheck:
        sys.exit(_run_healthcheck(cfg))

    # Initialize globals now (warm_cache) or lazily on first call
    # For stdio MCP servers we always warm since there's no "first call" phase
    log.info(f"Starting ado-docs-mcp server | corpus: {cfg.corpus_dir}")
    _init_globals(cfg)

    # Run stdio MCP server (blocks until stdin closes)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
