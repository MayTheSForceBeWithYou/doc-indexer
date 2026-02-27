"""Slug / text utilities."""
from __future__ import annotations

import re


def slugify(text: str, max_len: int = 60) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    return text[:max_len]


def extract_route_segments(route: str) -> list[str]:
    """Return the meaningful path segments of an /_apis/ route."""
    # Strip path params like {id}, {organization}
    cleaned = re.sub(r"\{[^}]+\}", "", route)
    # Split on / and filter empties
    parts = [p for p in cleaned.split("/") if p and p != "_apis"]
    return parts
