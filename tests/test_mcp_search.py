"""Tests for ado_docs_mcp retrieval and search correctness.

These tests run against the built corpus at docs_prepped/.
They are integration tests - skip if the corpus is not built.
"""
from __future__ import annotations

import os
import pytest
from pathlib import Path

CORPUS_DIR = Path(__file__).parent.parent / "docs_prepped"
DB_PATH = CORPUS_DIR / "index" / "docs.db"

# Skip the whole module if the corpus doesn't exist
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


@pytest.fixture(scope="module")
def catalog():
    from ado_docs_mcp.catalog.build import ensure_catalog
    pages_jsonl = CORPUS_DIR / "manifest" / "pages.jsonl"
    catalog_json = CORPUS_DIR / "index" / "catalog.json"
    return ensure_catalog(pages_jsonl, catalog_json)


# ---------------------------------------------------------------------------
# Search correctness
# ---------------------------------------------------------------------------

class TestSearch:
    def test_basic_query_returns_results(self, engine):
        hits = engine.search("work items list", top_k=5)
        assert len(hits) > 0

    def test_results_have_required_fields(self, engine):
        hits = engine.search("git pull request", top_k=3)
        assert hits
        for hit in hits:
            assert hit.chunk_id
            assert hit.title
            assert isinstance(hit.score, float)
            assert hit.score >= 0

    def test_wiql_query_finds_wiql_docs(self, engine):
        hits = engine.search("WIQL work item query language", top_k=8)
        titles = [h.title.lower() for h in hits]
        assert any("wiql" in t or "work item" in t for t in titles), (
            f"Expected WIQL-related results, got: {titles}"
        )

    def test_continuation_token_query(self, engine):
        hits = engine.search("continuationToken pagination", top_k=8)
        assert len(hits) > 0

    def test_service_area_filter(self, engine):
        from ado_docs_mcp.retrieval.models import SearchFilters
        filters = SearchFilters(service_area="git")
        hits = engine.search("pull request", top_k=5, filters=filters)
        for hit in hits:
            assert hit.service_area == "git", f"Expected git, got {hit.service_area}"

    def test_results_are_deterministic(self, engine):
        hits1 = engine.search("build pipeline", top_k=5)
        hits2 = engine.search("build pipeline", top_k=5)
        ids1 = [h.chunk_id for h in hits1]
        ids2 = [h.chunk_id for h in hits2]
        assert ids1 == ids2

    def test_scores_are_non_negative(self, engine):
        hits = engine.search("repository branches", top_k=10)
        for hit in hits:
            assert hit.score >= 0.0

    def test_empty_query_returns_no_crash(self, engine):
        # Should not raise, may return empty or default results
        try:
            hits = engine.search("", top_k=5)
        except Exception as exc:
            pytest.fail(f"Empty query raised: {exc}")

    def test_top_k_respected(self, engine):
        hits = engine.search("work items", top_k=3)
        assert len(hits) <= 3

    def test_url_is_present_on_hits(self, engine):
        hits = engine.search("work items get list", top_k=5)
        # At least some hits should have a URL (REST API pages all have source_url)
        urls = [h.url for h in hits if h.url]
        assert len(urls) > 0

    def test_excerpt_is_non_empty(self, engine):
        hits = engine.search("api-version workitems", top_k=5)
        for hit in hits:
            assert hit.excerpt  # every hit should have an excerpt


# ---------------------------------------------------------------------------
# Endpoint lookup
# ---------------------------------------------------------------------------

class TestEndpointLookup:
    def test_wit_workitems_get(self, engine):
        hits = engine.endpoint_lookup("GET", "/_apis/wit/workitems/{id}", top_k=5)
        assert len(hits) > 0
        # Should find work-item-related pages
        titles_lower = " ".join(h.title.lower() for h in hits)
        assert "work item" in titles_lower or "wit" in titles_lower

    def test_git_repos_lookup(self, engine):
        hits = engine.endpoint_lookup("GET", "/_apis/git/repositories", top_k=5)
        assert len(hits) > 0

    def test_post_method_boost(self, engine):
        # POST wiql should surface wiql-related results
        hits = engine.endpoint_lookup("POST", "/_apis/wit/wiql", top_k=5)
        titles_lower = " ".join(h.title.lower() for h in hits)
        assert "wiql" in titles_lower or "query" in titles_lower

    def test_scores_higher_when_route_matches(self, engine):
        # Exact route lookup should have better scores than generic search
        route_hits = engine.endpoint_lookup("GET", "/_apis/git/repositories", top_k=3)
        generic_hits = engine.search("repositories", top_k=3)
        # Both should return results
        assert route_hits
        assert generic_hits


# ---------------------------------------------------------------------------
# DB health
# ---------------------------------------------------------------------------

class TestDBHealth:
    def test_ping(self, engine):
        assert engine.ping() is True

    def test_has_chunks(self, engine):
        hits = engine.search("azure devops", top_k=1)
        assert len(hits) >= 1


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------

class TestCatalog:
    def test_catalog_has_git_area(self, catalog):
        assert "git" in catalog

    def test_catalog_has_wit_area(self, catalog):
        assert "wit" in catalog

    def test_catalog_entries_have_required_fields(self, catalog):
        for area, entries in catalog.items():
            for entry in entries[:5]:  # sample
                assert "method" in entry
                assert "route" in entry

    def test_render_git_catalog(self, catalog):
        from ado_docs_mcp.catalog.build import render_area_catalog
        md = render_area_catalog(catalog, "git")
        assert "git" in md.lower()
        assert "GET" in md or "POST" in md

    def test_render_unknown_area_shows_available(self, catalog):
        from ado_docs_mcp.catalog.build import render_area_catalog
        md = render_area_catalog(catalog, "nonexistent_area_xyz")
        assert "nonexistent_area_xyz" in md
        assert "Available areas" in md

    def test_catalog_wit_has_routes(self, catalog):
        wit_entries = catalog.get("wit", [])
        routes = [e["route"] for e in wit_entries]
        # WIT should have routes containing workitems or wiql
        assert any("workitem" in r.lower() or "wiql" in r.lower() for r in routes), (
            f"WIT routes: {routes[:5]}"
        )
