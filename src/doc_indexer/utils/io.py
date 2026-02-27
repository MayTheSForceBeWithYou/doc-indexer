"""File I/O utilities."""
import json
from pathlib import Path
from typing import Iterable, Iterator


def iter_markdown_files(root: Path, include_regex: list[str] = (), exclude_regex: list[str] = ()) -> Iterator[Path]:
    """Yield .md files under *root*, applying include/exclude regex filters on the path."""
    import re

    include_pats = [re.compile(p) for p in include_regex]
    exclude_pats = [re.compile(p) for p in exclude_regex]

    for path in sorted(root.rglob("*.md")):
        rel = path.as_posix()
        if include_pats and not any(p.search(rel) for p in include_pats):
            continue
        if any(p.search(rel) for p in exclude_pats):
            continue
        yield path


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_jsonl(path: Path, records: Iterable[dict]) -> int:
    """Write records as JSONL; returns count written."""
    count = 0
    with open(path, "w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            count += 1
    return count


def append_jsonl(path: Path, record: dict) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
