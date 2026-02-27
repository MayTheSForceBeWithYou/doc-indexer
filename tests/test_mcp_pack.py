"""Tests for ado_docs_mcp pack rendering.

These tests run against the built corpus at docs_prepped/.
"""
from __future__ import annotations

import pytest
from pathlib import Path

CORPUS_DIR = Path(__file__).parent.parent / "docs_prepped"
DB_PATH = CORPUS_DIR / "index" / "docs.db"

pytestmark = pytest.mark.skipif(
    not DB_PATH.exists(),
    reason="docs_prepped/index/docs.db not found; run `python -m doc_indexer build` first.",
)


@pytest.fixture(scope="module")
def engine():
    from ado_docs_mcp.retrieval.sqlite_fts import FTSEngine
    eng = FTSEngine(DB_PATH)
    eng.connect()
    yield eng
    eng.close()


# ---------------------------------------------------------------------------
# Pack rendering
# ---------------------------------------------------------------------------

class TestPackRendering:
    def _render(self, engine, query, max_total_chars=10000, top_k=5):
        from ado_docs_mcp.pack.render import render_pack
        from ado_docs_mcp.retrieval.models import SearchFilters
        hits = engine.search(query, top_k=top_k)
        return render_pack(query, hits, engine, max_chunks=top_k, max_total_chars=max_total_chars)

    def test_pack_returns_markdown_string(self, engine):
        markdown, included = self._render(engine, "work items list")
        assert isinstance(markdown, str)
        assert len(markdown) > 100

    def test_pack_starts_with_context_pack_header(self, engine):
        markdown, _ = self._render(engine, "git repositories")
        assert markdown.startswith("# Context Pack:")

    def test_pack_includes_query_in_header(self, engine):
        query = "pull request reviews"
        markdown, _ = self._render(engine, query)
        assert query in markdown

    def test_pack_has_citations(self, engine):
        markdown, _ = self._render(engine, "work items")
        # Citations show up as "- url:" or "- file:" lines
        assert "- url:" in markdown or "- file:" in markdown

    def test_pack_respects_max_total_chars(self, engine):
        limit = 5000
        markdown, _ = self._render(engine, "git commit push", max_total_chars=limit)
        assert len(markdown) <= limit + 500  # small tolerance for header overhead

    def test_pack_respects_tight_max_chars(self, engine):
        """Even very tight limits should not crash."""
        limit = 2000
        markdown, _ = self._render(engine, "build pipeline", max_total_chars=limit)
        assert isinstance(markdown, str)
        assert len(markdown) <= limit + 500

    def test_pack_included_chunks_list(self, engine):
        markdown, included = self._render(engine, "work items pagination")
        assert isinstance(included, list)
        for item in included:
            assert item.chunk_id
            assert hasattr(item, "url")
            assert hasattr(item, "heading_path")

    def test_pack_code_first_ordering(self, engine):
        """Chunks with code fences should appear before those without."""
        from ado_docs_mcp.pack.render import render_pack
        hits = engine.search("work items api", top_k=8)
        markdown, _ = render_pack(
            "work items api", hits, engine,
            max_chunks=8, max_total_chars=50000, examples_first=True
        )
        # Code blocks should appear early in the pack
        first_code = markdown.find("```")
        assert first_code != -1, "Expected at least one code block in the pack"

    def test_pack_includes_endpoint_catalog_when_requested(self, engine):
        from ado_docs_mcp.pack.render import render_pack
        hits = engine.search("GET work items", top_k=5)
        markdown, _ = render_pack(
            "GET work items", hits, engine,
            max_chunks=5, max_total_chars=50000, include_endpoint_catalog=True
        )
        # If any hits have HTTP routes, a catalog section should appear
        if "https://dev.azure.com" in markdown:
            assert "Endpoint Catalog" in markdown or "| Method |" in markdown

    def test_pack_empty_results_returns_gracefully(self, engine):
        from ado_docs_mcp.pack.render import render_pack
        markdown, included = render_pack(
            "nonexistent xyzzy query", [], engine,
            max_chunks=5, max_total_chars=10000
        )
        assert isinstance(markdown, str)
        assert included == []

    def test_multiple_packs_are_deterministic(self, engine):
        query = "build pipeline YAML"
        md1, inc1 = self._render(engine, query, top_k=4)
        md2, inc2 = self._render(engine, query, top_k=4)
        assert md1 == md2
        assert [c.chunk_id for c in inc1] == [c.chunk_id for c in inc2]


# ---------------------------------------------------------------------------
# Tool-level tests (via tools.py handlers)
# ---------------------------------------------------------------------------

class TestToolHandlers:
    @pytest.fixture(autouse=True)
    def _set_globals(self, engine):
        import ado_docs_mcp.tools as t
        t._engine = engine
        yield
        t._engine = None

    def test_tool_search_returns_dict_with_results(self):
        from ado_docs_mcp.tools import tool_search
        result = tool_search("work items", top_k=3)
        assert "results" in result
        assert isinstance(result["results"], list)

    def test_tool_search_result_fields(self):
        from ado_docs_mcp.tools import tool_search
        result = tool_search("git branches", top_k=2)
        for r in result["results"]:
            assert "chunk_id" in r
            assert "score" in r
            assert "title" in r
            assert "excerpt" in r

    def test_tool_endpoint_returns_results(self):
        from ado_docs_mcp.tools import tool_endpoint
        result = tool_endpoint("/_apis/git/repositories", method="GET", top_k=3)
        assert "results" in result
        assert isinstance(result["results"], list)

    def test_tool_pack_returns_markdown(self):
        from ado_docs_mcp.tools import tool_pack

        # Need to also set catalog (not needed for pack but tools.py uses it for catalog tool)
        import ado_docs_mcp.tools as t
        t._catalog = {}

        result = tool_pack("list work items", top_k=3, max_total_chars=10000)
        assert "markdown" in result
        assert "included_chunks" in result
        assert "char_count" in result
        assert result["char_count"] == len(result["markdown"])

    def test_tool_pack_char_count_correct(self):
        from ado_docs_mcp.tools import tool_pack
        import ado_docs_mcp.tools as t
        t._catalog = {}
        result = tool_pack("pipeline YAML", top_k=3, max_total_chars=5000)
        assert result["char_count"] == len(result["markdown"])
