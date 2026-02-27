"""Tests for normalize.py."""
import pytest

from doc_indexer.config import NormalizationConfig
from doc_indexer.normalize import normalize, parse_front_matter


# ---------------------------------------------------------------------------
# parse_front_matter
# ---------------------------------------------------------------------------

class TestParseFrontMatter:
    def test_extracts_yaml(self):
        text = '---\ntitle: "My Page"\nsite: ado-rest\n---\n# Body here'
        fm, body = parse_front_matter(text)
        assert fm["title"] == "My Page"
        assert fm["site"] == "ado-rest"
        assert body.startswith("# Body here")

    def test_returns_empty_dict_when_no_front_matter(self):
        text = "# Just a heading\n\nSome content."
        fm, body = parse_front_matter(text)
        assert fm == {}
        assert body == text

    def test_strips_leading_newline_from_body(self):
        text = "---\nkey: val\n---\n\nFirst line."
        _, body = parse_front_matter(text)
        assert body.startswith("First line.")

    def test_handles_unclosed_front_matter(self):
        text = "---\nkey: val\n"
        fm, body = parse_front_matter(text)
        assert fm == {}
        assert body == text

    def test_real_file_fixture(self):
        fixture = (
            "tests/fixtures/sample_rest_endpoint.md"
        )
        text = open(fixture, encoding="utf-8").read()
        fm, body = parse_front_matter(text)
        assert "source_url" in fm
        assert "fetched_at" in fm
        assert "# Work Items" in body


# ---------------------------------------------------------------------------
# normalize: boilerplate removal
# ---------------------------------------------------------------------------

class TestNormalizeBoilerplate:
    def _cfg(self, **kw) -> NormalizationConfig:
        defaults = dict(
            strip_front_matter=False,
            remove_common_sections=["In this article", "Related", "Feedback", "Next steps"],
            fix_relative_links=False,
            collapse_blank_lines=True,
        )
        defaults.update(kw)
        return NormalizationConfig(**defaults)

    def test_removes_in_this_article_line(self):
        content = "In this article\n\n# Main heading\n\nContent here."
        result = normalize(content, self._cfg())
        assert "In this article" not in result

    def test_removes_article_date_line(self):
        content = "Article • 01/15/2024\n\n# Heading\n\nContent."
        result = normalize(content, self._cfg())
        assert "Article" not in result or "01/15/2024" not in result

    def test_removes_minutes_to_read_line(self):
        content = "5 minutes to read\n\n# Heading\n\nContent."
        result = normalize(content, self._cfg())
        assert "minutes to read" not in result

    def test_removes_related_section(self):
        content = (
            "# Main\n\nContent paragraph.\n\n"
            "## Related\n\n- [Link 1](http://example.com)\n- [Link 2](http://example.com)\n\n"
            "## Another Section\n\nMore content."
        )
        result = normalize(content, self._cfg())
        assert "Related" not in result
        assert "Another Section" in result

    def test_removes_feedback_section(self):
        content = "# Title\n\nSome content.\n\n## Feedback\n\nWas this page helpful?\n\n## Next\n\nContent."
        result = normalize(content, self._cfg())
        assert "Was this page helpful" not in result

    def test_collapses_blank_lines(self):
        content = "Line 1\n\n\n\n\nLine 2"
        result = normalize(content, self._cfg())
        # Should have at most 2 consecutive blank lines
        assert "\n\n\n\n" not in result

    def test_removes_back_to_top(self):
        content = "# Heading\n\nContent.\n\nBack to top\n\nMore content."
        result = normalize(content, self._cfg())
        assert "Back to top" not in result

    def test_preserves_code_fences(self):
        content = (
            "# Heading\n\n"
            "```http\n"
            "GET https://dev.azure.com/{org}/_apis/wit/workitems/{id}?api-version=7.2\n"
            "```\n\n"
            "More text."
        )
        result = normalize(content, self._cfg())
        assert "```http" in result
        assert "GET https://dev.azure.com" in result

    def test_normalizes_heading_whitespace(self):
        content = "#  Double space heading\n\nContent."
        result = normalize(content, self._cfg())
        assert "# Double space heading" in result
        assert "#  " not in result


# ---------------------------------------------------------------------------
# normalize: link fixing
# ---------------------------------------------------------------------------

class TestNormalizeLinkFixing:
    def _cfg(self) -> NormalizationConfig:
        return NormalizationConfig(
            strip_front_matter=False,
            remove_common_sections=[],
            fix_relative_links=True,
            collapse_blank_lines=False,
        )

    def test_converts_root_relative_links(self):
        content = "See [this guide](/en-us/azure/devops/guide)."
        source_url = "https://learn.microsoft.com/en-us/rest/api/azure/devops/"
        result = normalize(content, self._cfg(), source_url=source_url)
        assert "https://learn.microsoft.com/en-us/azure/devops/guide" in result

    def test_leaves_absolute_links_alone(self):
        content = "See [this guide](https://example.com/guide)."
        result = normalize(content, self._cfg(), source_url="https://learn.microsoft.com/")
        assert "https://example.com/guide" in result

    def test_no_url_no_change(self):
        content = "See [this guide](/en-us/guide)."
        result = normalize(content, self._cfg(), source_url=None)
        assert "/en-us/guide" in result

    def test_excludes_configured_regex(self):
        # The regex matches a bare line, not a heading; test with a plain boilerplate line
        content = "In this article\n\nContent.\n\nSome more."
        cfg = NormalizationConfig(
            remove_common_sections=[],
            fix_relative_links=False,
            collapse_blank_lines=False,
        )
        result = normalize(content, cfg, exclude_markdown_regexes=["^In this article$"])
        assert "In this article" not in result
