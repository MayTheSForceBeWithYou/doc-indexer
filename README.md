# doc-indexer + ado-docs-mcp

Local indexing pipeline and MCP server for Azure DevOps REST API documentation.

## Overview

Two packages in one repo:

| Package | Purpose |
| --- | --- |
| `doc_indexer` | Crawl → Normalize → Chunk → Index your scraped Markdown files |
| `ado_docs_mcp` | MCP server that exposes the index as AI-callable tools |

---

## 1. Build the doc corpus

### Prerequisites

```bash
# Create and activate a virtual environment
python -m venv .venv && source .venv/bin/activate

# Install with all dependencies
pip install -e ".[dev]"
```

### Run the build pipeline

```bash
python -m doc_indexer build --config configs/ado_rest.yaml
```

This processes your scraped Markdown from `docs_raw/` and produces:

```
docs_prepped/
  index/
    docs.db          # SQLite FTS5 index
    catalog.json     # Endpoint catalog (built on first MCP server start)
  manifest/
    pages.jsonl      # Per-page metadata
    chunks.jsonl     # Per-chunk records
  reports/
    stats.json
    coverage.md
    duplicates.jsonl
```

**Incremental update** (only reprocess changed files):

```bash
python -m doc_indexer update --config configs/ado_rest.yaml
```

---

## 2. Start the MCP server

```bash
# Point at the built corpus (default: ./docs_prepped)
export ADO_DOCS_CORPUS_DIR=/abs/path/to/docs_prepped
python -m ado_docs_mcp.server

# Or pass directly:
python -m ado_docs_mcp.server --corpus-dir ./docs_prepped

# With verbose logging:
python -m ado_docs_mcp.server --log-level DEBUG

# Healthcheck (exits 0 on success, 1 on failure):
python -m ado_docs_mcp.server --healthcheck
```

---

## 3. Configure Claude Code (MCP)

Add to your Claude Code MCP configuration (`.claude/mcp.json` or via `claude mcp add`):

```json
{
  "mcpServers": {
    "ado-docs": {
      "command": "/abs/path/to/.venv/bin/python",
      "args": ["-m", "ado_docs_mcp.server", "--corpus-dir", "/abs/path/to/docs_prepped"],
      "env": {}
    }
  }
}
```

Or using the installed script entry point:

```json
{
  "mcpServers": {
    "ado-docs": {
      "command": "/abs/path/to/.venv/bin/ado-docs-mcp",
      "args": ["--corpus-dir", "/abs/path/to/docs_prepped"]
    }
  }
}
```

### Configure Cursor

In Cursor's MCP settings (`~/.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "ado-docs": {
      "command": "python",
      "args": ["-m", "ado_docs_mcp.server"],
      "env": {
        "ADO_DOCS_CORPUS_DIR": "/abs/path/to/docs_prepped"
      }
    }
  }
}
```

---

## 4. Available MCP tools

### `ado_docs.search`

Search the documentation by free-text query.

**Input:**
```json
{
  "query": "continuation token work items pagination",
  "top_k": 8,
  "service_area": "wit",
  "api_version": "7.2"
}
```

**Output:**
```json
{
  "results": [
    {
      "chunk_id": "abc123_c0003",
      "score": 4.21,
      "title": "Wiql - Query By Wiql",
      "heading_path": "Wiql - Query By Wiql > URI Parameters",
      "url": "https://learn.microsoft.com/en-us/rest/api/azure/devops/wit/wiql/query-by-wiql",
      "file_path": "ado-rest/en-us-rest-api-azure-devops-wit-wiql-query-by-wiql.md",
      "service_area": "wit",
      "excerpt": "…the continuationToken field. To retrieve the next page…"
    }
  ]
}
```

---

### `ado_docs.pack`

Retrieve top chunks and render a paste-ready Markdown context pack.

**Input:**
```json
{
  "query": "Implement list work items with pagination",
  "top_k": 12,
  "max_total_chars": 45000,
  "service_area": "wit"
}
```

**Output:**
```json
{
  "markdown": "# Context Pack: Implement list work items with pagination\n\n...",
  "included_chunks": [
    { "chunk_id": "...", "url": "...", "heading_path": "..." }
  ],
  "char_count": 18432
}
```

---

### `ado_docs.endpoint`

Find docs for a specific HTTP endpoint.

**Input:**
```json
{
  "route_or_slug": "/_apis/wit/workitems/{id}",
  "method": "GET",
  "top_k": 8
}
```

**Output:** same shape as `ado_docs.search`.

---

### `ado_docs.catalog`

Browse all endpoints for a service area.

**Input:**
```json
{ "service_area": "git" }
```

**Output:**
```json
{
  "markdown": "# Endpoint Catalog: git\n\n| Method | Route | API Version | Title |\n...",
  "available_areas": ["analytics", "build", "git", "graph", "wit", ...]
}
```

---

## 5. CLI commands

```bash
# Build from scratch
python -m doc_indexer build --config configs/ado_rest.yaml

# Incremental update
python -m doc_indexer update --config configs/ado_rest.yaml

# Keyword search
python -m doc_indexer query "continuation token work items" --top 8
python -m doc_indexer query "git pull request" --area git --top 5

# Generate a context pack file
python -m doc_indexer pack "Implement list work items with pagination" --top 12

# Show index statistics
python -m doc_indexer stats
```

---

## 6. Run tests

```bash
# All tests (requires built corpus at ./docs_prepped)
python -m pytest tests/ -v

# MCP-specific tests only
python -m pytest tests/test_mcp_search.py tests/test_mcp_pack.py -v

# doc-indexer core tests only (no corpus needed)
python -m pytest tests/test_normalize.py tests/test_chunking.py -v
```

---

## Architecture

```
docs_raw/                        ← scraped Markdown (input)
  learn.microsoft.com/
    ado-rest/
    ado-analytics/
    ado-extensions/
    microsoft-graph/

doc_indexer pipeline:
  normalize.py    ← boilerplate removal, link fixing
  parse.py        ← metadata: title, service_area, HTTP routes, api-version
  chunk.py        ← heading-aware, code-block-safe chunker
  dedupe.py       ← SHA-256 exact dedup + optional SimHash near-dedup
  storage/        ← SQLite FTS5 + JSONL manifests

ado_docs_mcp server:
  retrieval/      ← FTS5 queries + score boosts (HTTP method, /_apis/, api-version)
  pack/           ← Markdown context pack rendering with char budget
  catalog/        ← Endpoint catalog from pages.jsonl
  server.py       ← FastMCP server exposing 4 tools via stdio transport
```
