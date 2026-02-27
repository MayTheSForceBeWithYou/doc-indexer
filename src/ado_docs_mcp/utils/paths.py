"""Path helpers."""
from __future__ import annotations

from pathlib import Path


def resolve_corpus_dir(corpus_dir: str | Path | None) -> Path:
    import os

    if corpus_dir:
        return Path(corpus_dir).resolve()
    if env := os.environ.get("ADO_DOCS_CORPUS_DIR"):
        return Path(env).resolve()
    return (Path.cwd() / "docs_prepped").resolve()
