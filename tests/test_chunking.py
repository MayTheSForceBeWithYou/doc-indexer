"""Tests for chunk.py."""
import pytest

from doc_indexer.chunk import Chunk, chunk_document
from doc_indexer.config import ChunkingConfig


def _cfg(**kw) -> ChunkingConfig:
    defaults = dict(
        strategy="by_heading",
        max_chars=2000,
        min_chars=100,
        overlap_chars=0,
        preserve_code_blocks=True,
        include_heading_path=True,
    )
    defaults.update(kw)
    return ChunkingConfig(**defaults)


PAGE_ID = "test_page"


# ---------------------------------------------------------------------------
# Basic splitting
# ---------------------------------------------------------------------------

class TestBasicSplitting:
    def test_single_chunk_for_short_doc(self):
        content = "# Title\n\nShort content."
        chunks = chunk_document(PAGE_ID, content, _cfg())
        assert len(chunks) == 1
        assert "Short content" in chunks[0].text

    def test_splits_at_h2_boundaries(self):
        content = (
            "## Section A\n\n" + "a " * 60 + "\n\n"
            "## Section B\n\n" + "b " * 60 + "\n\n"
            "## Section C\n\n" + "c " * 60
        )
        chunks = chunk_document(PAGE_ID, content, _cfg(min_chars=50))
        # Each section should be its own chunk (or merged if too small)
        texts = " ".join(c.text for c in chunks)
        assert "Section A" in texts
        assert "Section B" in texts
        assert "Section C" in texts

    def test_heading_path_tracks_hierarchy(self):
        content = (
            "## Get Work Item\n\nSome description.\n\n"
            "### URI Parameters\n\n" + "x " * 60 + "\n\n"
            "### Response\n\n" + "y " * 60
        )
        chunks = chunk_document(PAGE_ID, content, _cfg(min_chars=50))
        paths = [c.heading_path for c in chunks]
        # At least one chunk should have the nested path
        assert any("Get Work Item" in p for p in paths)
        assert any("URI Parameters" in p or "Response" in p for p in paths)

    def test_chunk_ids_are_unique(self):
        content = "\n\n".join(
            f"## Section {i}\n\n" + f"Content {i} " * 40
            for i in range(5)
        )
        chunks = chunk_document(PAGE_ID, content, _cfg(min_chars=50))
        ids = [c.chunk_id for c in chunks]
        assert len(ids) == len(set(ids)), "Chunk IDs must be unique"

    def test_chunk_ids_include_page_id(self):
        content = "## Title\n\nContent."
        chunks = chunk_document(PAGE_ID, content, _cfg())
        assert all(PAGE_ID in c.chunk_id for c in chunks)

    def test_content_hash_matches_text(self):
        from doc_indexer.utils.hashing import sha256_str
        content = "## Heading\n\nSome text."
        chunks = chunk_document(PAGE_ID, content, _cfg())
        for chunk in chunks:
            assert chunk.content_hash == sha256_str(chunk.text)

    def test_char_count_matches_text_length(self):
        content = "## Heading\n\nSome content here."
        chunks = chunk_document(PAGE_ID, content, _cfg())
        for chunk in chunks:
            assert chunk.char_count == len(chunk.text)


# ---------------------------------------------------------------------------
# Code fence preservation
# ---------------------------------------------------------------------------

class TestCodeFencePreservation:
    def test_does_not_split_inside_code_fence(self):
        # Make a code block that would exceed max_chars if we were going to split
        long_code = "x = 1\n" * 200  # ~1200 chars
        content = (
            "## Heading\n\n"
            "Some text before.\n\n"
            "```python\n"
            + long_code
            + "```\n\n"
            "Text after."
        )
        chunks = chunk_document(PAGE_ID, content, _cfg(max_chars=500, min_chars=50))
        # The code block must not be split across chunks
        for chunk in chunks:
            opens = chunk.text.count("```")
            # Even number of ``` means balanced fences (or zero)
            if "```python" in chunk.text:
                assert chunk.text.count("```") % 2 == 0, (
                    f"Unbalanced code fences in chunk:\n{chunk.text[:300]}"
                )

    def test_heading_inside_code_fence_not_treated_as_heading(self):
        content = (
            "## Real Heading\n\n"
            "Text.\n\n"
            "```markdown\n"
            "## Fake Heading Inside Fence\n"
            "This should not trigger a split.\n"
            "```\n\n"
            "More text."
        )
        chunks = chunk_document(PAGE_ID, content, _cfg(min_chars=10))
        # "Fake Heading Inside Fence" should appear inside a chunk, not as a heading path
        paths = [c.heading_path for c in chunks]
        assert not any("Fake Heading Inside Fence" in p for p in paths)

    def test_tilde_fence_preserved(self):
        content = (
            "## Heading\n\n"
            "~~~bash\n"
            "echo hello\n"
            "~~~\n\n"
            "After."
        )
        chunks = chunk_document(PAGE_ID, content, _cfg())
        full_text = " ".join(c.text for c in chunks)
        assert "~~~bash" in full_text
        assert "echo hello" in full_text

    def test_http_fence_with_url_preserved(self):
        content = (
            "## Get Work Item\n\n"
            "```http\n"
            "GET https://dev.azure.com/{org}/_apis/wit/workitems/{id}?api-version=7.2\n"
            "```\n\n"
            "### URI Parameters\n\n" + "p " * 60
        )
        chunks = chunk_document(PAGE_ID, content, _cfg(min_chars=50))
        full_text = " ".join(c.text for c in chunks)
        assert "GET https://dev.azure.com" in full_text


# ---------------------------------------------------------------------------
# Max/min chars enforcement
# ---------------------------------------------------------------------------

class TestSizeLimits:
    def test_force_splits_on_max_chars(self):
        # Many short lines under one heading so force-split fires mid-section
        body_lines = "\n".join(f"word{i} sentence content here." for i in range(100))
        long_content = f"## Big Section\n\n{body_lines}"  # ~3000+ chars
        chunks = chunk_document(PAGE_ID, long_content, _cfg(max_chars=500, min_chars=50))
        assert len(chunks) >= 2, "Long section should be force-split into multiple chunks"

    def test_merges_small_chunks(self):
        # Several tiny sections that should be merged
        content = "\n\n".join(
            f"## Section {i}\n\nTiny content." for i in range(6)
        )
        chunks = chunk_document(PAGE_ID, content, _cfg(max_chars=5000, min_chars=500))
        # Should have fewer chunks than sections due to merging
        assert len(chunks) < 6

    def test_empty_document_returns_no_chunks(self):
        chunks = chunk_document(PAGE_ID, "", _cfg())
        assert chunks == []

    def test_whitespace_only_returns_no_chunks(self):
        chunks = chunk_document(PAGE_ID, "   \n\n   \n", _cfg())
        assert chunks == []


# ---------------------------------------------------------------------------
# Overlap
# ---------------------------------------------------------------------------

class TestOverlap:
    def test_overlap_prepends_previous_chunk_suffix(self):
        long_a = "word " * 100  # 500 chars
        long_b = "other " * 100
        content = f"## Section A\n\n{long_a}\n\n## Section B\n\n{long_b}"
        chunks = chunk_document(PAGE_ID, content, _cfg(min_chars=100, overlap_chars=100))
        assert len(chunks) >= 2
        # Second chunk should contain some text from first chunk
        if len(chunks) >= 2:
            first_words = chunks[0].text.split()[-5:]
            second_text = chunks[1].text
            # At least some words from the end of chunk 0 should appear in chunk 1
            assert any(w in second_text for w in first_words)

    def test_no_overlap_when_zero(self):
        long_a = "alpha " * 100
        long_b = "beta " * 100
        content = f"## Section A\n\n{long_a}\n\n## Section B\n\n{long_b}"
        chunks_no_overlap = chunk_document(PAGE_ID, content, _cfg(min_chars=100, overlap_chars=0))
        chunks_overlap = chunk_document(PAGE_ID, content, _cfg(min_chars=100, overlap_chars=200))
        if len(chunks_no_overlap) >= 2 and len(chunks_overlap) >= 2:
            assert len(chunks_overlap[1].text) > len(chunks_no_overlap[1].text)


# ---------------------------------------------------------------------------
# URL normalization (via utils.urls)
# ---------------------------------------------------------------------------

class TestURLNormalization:
    def test_slugify_basic(self):
        from doc_indexer.utils.urls import slugify
        assert slugify("Hello World!") == "hello-world"

    def test_slugify_strips_special_chars(self):
        from doc_indexer.utils.urls import slugify
        assert slugify("API v7.2-preview.1") == "api-v72-preview1"

    def test_slugify_max_length(self):
        from doc_indexer.utils.urls import slugify
        long = "a" * 100
        assert len(slugify(long, max_len=30)) <= 30

    def test_fix_relative_links_root_relative(self):
        from doc_indexer.utils.urls import fix_relative_links
        content = "See [docs](/en-us/azure/devops/)."
        result = fix_relative_links(content, "https://learn.microsoft.com/en-us/rest/")
        assert "https://learn.microsoft.com/en-us/azure/devops/" in result

    def test_fix_relative_links_absolute_untouched(self):
        from doc_indexer.utils.urls import fix_relative_links
        content = "See [docs](https://external.com/page)."
        result = fix_relative_links(content, "https://learn.microsoft.com/")
        assert "https://external.com/page" in result

    def test_strip_view_param(self):
        from doc_indexer.utils.urls import strip_view_param
        url = "https://learn.microsoft.com/en-us/rest/api/azure/devops/wit?view=azure-devops-rest-7.2"
        cleaned = strip_view_param(url)
        assert "view=" not in cleaned
        assert "learn.microsoft.com" in cleaned
