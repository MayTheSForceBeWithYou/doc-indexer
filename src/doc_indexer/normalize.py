"""Markdown normalization: front matter parsing, boilerplate removal, link fixing."""
from __future__ import annotations

import re
from typing import Any

import yaml

from doc_indexer.config import NormalizationConfig
from doc_indexer.utils.urls import fix_relative_links

# ---------------------------------------------------------------------------
# Front matter parsing
# ---------------------------------------------------------------------------

_FM_BOUNDARY = re.compile(r'^---\s*$', re.MULTILINE)


def parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """Extract YAML front matter from a Markdown string.

    Returns (metadata_dict, body_text).  If no front matter is found,
    returns ({}, text) unchanged.
    """
    if not text.startswith("---"):
        return {}, text

    lines = text.split("\n")
    # Find closing ---
    end_idx = None
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end_idx = i
            break

    if end_idx is None:
        return {}, text

    fm_text = "\n".join(lines[1:end_idx])
    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    try:
        fm = yaml.safe_load(fm_text) or {}
    except yaml.YAMLError:
        fm = {}
    return fm, body


# ---------------------------------------------------------------------------
# Boilerplate / nav cruft patterns
# ---------------------------------------------------------------------------

# Lines that appear verbatim as MS Learn navigation artifacts
_BOILERPLATE_EXACT: set[str] = {
    "In this article",
    "Back to top",
    "Submit and view feedback for",
    "View all page feedback",
    "This browser is no longer supported.",
}

# Regex patterns for lines to drop entirely
_BOILERPLATE_LINE_RE = re.compile(
    r"""^(
        Article\s*[•·]\s*\d{2}/\d{2}/\d{4}  |  # "Article • 01/01/2024"
        \d+\s+minutes?\s+to\s+read             |  # "5 minutes to read"
        \[\s*!\[.*?\]\(.*?\)\s*\]              |  # badge image links (nav)
        Applies\s+to:\s+                          # "Applies to: ..."
    )""",
    re.VERBOSE | re.IGNORECASE,
)


def _should_drop_line(line: str, exclude_regexes: list[re.Pattern]) -> bool:
    stripped = line.strip()
    if stripped in _BOILERPLATE_EXACT:
        return True
    if _BOILERPLATE_LINE_RE.match(stripped):
        return True
    for pat in exclude_regexes:
        if pat.match(stripped):
            return True
    return False


# ---------------------------------------------------------------------------
# Section removal helpers
# ---------------------------------------------------------------------------

_HEADING_RE = re.compile(r'^(#{1,6})\s+(.+)$')


def _heading_matches_section(heading_text: str, section_titles: list[str]) -> bool:
    """Return True if the heading text matches one of the removal targets."""
    h = heading_text.strip().rstrip(':')
    return any(h.lower() == s.lower() for s in section_titles)


def _remove_sections(lines: list[str], section_titles: list[str]) -> list[str]:
    """Drop heading + all content until the next heading of same/higher level."""
    if not section_titles:
        return lines

    result: list[str] = []
    skip_until_level: int | None = None

    for line in lines:
        m = _HEADING_RE.match(line)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            if skip_until_level is not None:
                # End skip if we hit a heading of same or higher level
                if level <= skip_until_level:
                    skip_until_level = None
                    result.append(line)
                # else: still inside the section to remove
            else:
                if _heading_matches_section(title, section_titles):
                    skip_until_level = level
                    # Don't append the heading itself
                else:
                    result.append(line)
        else:
            if skip_until_level is None:
                result.append(line)

    return result


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def normalize(
    content: str,
    cfg: NormalizationConfig,
    source_url: str | None = None,
    exclude_markdown_regexes: list[str] | None = None,
) -> str:
    """Apply all normalization rules to a Markdown body (no front matter)."""
    exclude_pats = [re.compile(p, re.MULTILINE) for p in (exclude_markdown_regexes or [])]

    lines = content.split("\n")

    # 1. Drop boilerplate lines
    lines = [ln for ln in lines if not _should_drop_line(ln, exclude_pats)]

    # 2. Remove configured sections (e.g., "In this article")
    lines = _remove_sections(lines, cfg.remove_common_sections)

    # 3. Normalize heading whitespace (ensure single space after #)
    normalized: list[str] = []
    for ln in lines:
        m = _HEADING_RE.match(ln)
        if m:
            hashes = m.group(1)
            title = m.group(2).strip()
            normalized.append(f"{hashes} {title}")
        else:
            normalized.append(ln)
    lines = normalized

    # 4. Collapse excessive blank lines (> 2 → 2)
    if cfg.collapse_blank_lines:
        collapsed: list[str] = []
        blank_count = 0
        for ln in lines:
            if ln.strip() == "":
                blank_count += 1
                if blank_count <= 2:
                    collapsed.append(ln)
            else:
                blank_count = 0
                collapsed.append(ln)
        lines = collapsed

    result = "\n".join(lines)

    # 5. Fix relative links → absolute
    if cfg.fix_relative_links and source_url:
        result = fix_relative_links(result, source_url)

    return result.strip()
