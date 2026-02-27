"""Configuration for the ado-docs-mcp server.

Priority (highest first):
  1. Explicit corpus_dir argument passed to Config()
  2. ADO_DOCS_CORPUS_DIR environment variable
  3. Default: ./docs_prepped (relative to CWD)
"""
from __future__ import annotations

import os
from pathlib import Path


_DEFAULT_CORPUS = "docs_prepped"


class Config:
    def __init__(self, corpus_dir: str | Path | None = None) -> None:
        if corpus_dir:
            self.corpus_dir = Path(corpus_dir).resolve()
        elif env := os.environ.get("ADO_DOCS_CORPUS_DIR"):
            self.corpus_dir = Path(env).resolve()
        else:
            self.corpus_dir = (Path.cwd() / _DEFAULT_CORPUS).resolve()

    @property
    def db_path(self) -> Path:
        return self.corpus_dir / "index" / "docs.db"

    @property
    def pages_jsonl(self) -> Path:
        return self.corpus_dir / "manifest" / "pages.jsonl"

    @property
    def chunks_jsonl(self) -> Path:
        return self.corpus_dir / "manifest" / "chunks.jsonl"

    @property
    def catalog_json(self) -> Path:
        return self.corpus_dir / "index" / "catalog.json"

    def validate(self) -> None:
        if not self.db_path.exists():
            raise FileNotFoundError(
                f"docs.db not found at {self.db_path}. "
                "Run `python -m doc_indexer build` first, or set ADO_DOCS_CORPUS_DIR."
            )
        if not self.pages_jsonl.exists():
            raise FileNotFoundError(f"pages.jsonl not found at {self.pages_jsonl}.")

    def __repr__(self) -> str:
        return f"Config(corpus_dir={self.corpus_dir})"
