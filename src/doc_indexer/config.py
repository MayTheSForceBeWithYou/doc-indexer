"""Configuration schema and loader."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


# ---------------------------------------------------------------------------
# Sub-configs
# ---------------------------------------------------------------------------

@dataclass
class FiltersConfig:
    include_path_regex: list[str] = field(default_factory=list)
    exclude_path_regex: list[str] = field(default_factory=list)
    exclude_markdown_regex: list[str] = field(default_factory=list)


@dataclass
class NormalizationConfig:
    strip_front_matter: bool = False
    remove_common_sections: list[str] = field(
        default_factory=lambda: ["In this article", "Related", "Feedback", "Next steps"]
    )
    fix_relative_links: bool = True
    collapse_blank_lines: bool = True


@dataclass
class DedupeConfig:
    method: str = "content_hash"   # content_hash | simhash
    near_dupe: bool = False
    simhash_threshold: int = 4     # max Hamming distance


@dataclass
class MetadataExtractionConfig:
    infer_service_area: bool = True
    infer_http_method_and_route: bool = True
    infer_api_version: bool = True
    title_sources: list[str] = field(
        default_factory=lambda: ["front_matter.title", "h1"]
    )
    url_sources: list[str] = field(
        default_factory=lambda: ["front_matter.source_url"]
    )


@dataclass
class ChunkingConfig:
    strategy: str = "by_heading"
    max_chars: int = 6000
    min_chars: int = 800
    overlap_chars: int = 400
    preserve_code_blocks: bool = True
    include_heading_path: bool = True


@dataclass
class VectorConfig:
    enabled: bool = False
    backend: str = "chroma"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"


@dataclass
class IndexingConfig:
    sqlite_fts: bool = True
    vector: VectorConfig = field(default_factory=VectorConfig)


@dataclass
class RankingConfig:
    hybrid: bool = False
    bm25_weight: float = 0.7
    semantic_weight: float = 0.3


@dataclass
class PacksConfig:
    max_chunks: int = 14
    max_total_chars: int = 45000
    include_endpoint_catalog: bool = True
    include_examples_first: bool = True


# ---------------------------------------------------------------------------
# Top-level config
# ---------------------------------------------------------------------------

@dataclass
class Config:
    name: str
    input_dir: Path
    output_dir: Path
    filters: FiltersConfig = field(default_factory=FiltersConfig)
    normalization: NormalizationConfig = field(default_factory=NormalizationConfig)
    dedupe: DedupeConfig = field(default_factory=DedupeConfig)
    metadata_extraction: MetadataExtractionConfig = field(default_factory=MetadataExtractionConfig)
    chunking: ChunkingConfig = field(default_factory=ChunkingConfig)
    indexing: IndexingConfig = field(default_factory=IndexingConfig)
    ranking: RankingConfig = field(default_factory=RankingConfig)
    packs: PacksConfig = field(default_factory=PacksConfig)

    # Derived paths (set after construction)
    @property
    def manifest_dir(self) -> Path:
        return self.output_dir / "manifest"

    @property
    def index_dir(self) -> Path:
        return self.output_dir / "index"

    @property
    def packs_dir(self) -> Path:
        return self.output_dir / "packs"

    @property
    def reports_dir(self) -> Path:
        return self.output_dir / "reports"

    @property
    def db_path(self) -> Path:
        return self.index_dir / "docs.db"


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------

def load_config(path: str | Path) -> Config:
    """Load a Config from a YAML file, resolving paths relative to CWD."""
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return _build_config(data)


def _build_config(data: dict[str, Any]) -> Config:
    def _dc(cls, d):
        """Populate a dataclass from a dict, ignoring unknown keys."""
        if not d:
            return cls()
        import dataclasses
        known = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in known})

    filters = _dc(FiltersConfig, data.get("filters", {}))
    norm = _dc(NormalizationConfig, data.get("normalization", {}))
    dedupe = _dc(DedupeConfig, data.get("dedupe", {}))
    meta = _dc(MetadataExtractionConfig, data.get("metadata_extraction", {}))
    chunking = _dc(ChunkingConfig, data.get("chunking", {}))

    vec_data = data.get("indexing", {}).get("vector", {})
    vector = _dc(VectorConfig, vec_data)
    indexing = IndexingConfig(
        sqlite_fts=data.get("indexing", {}).get("sqlite_fts", True),
        vector=vector,
    )

    ranking = _dc(RankingConfig, data.get("ranking", {}))
    packs = _dc(PacksConfig, data.get("packs", {}))

    return Config(
        name=data["name"],
        input_dir=Path(data["input_dir"]),
        output_dir=Path(data["output_dir"]),
        filters=filters,
        normalization=norm,
        dedupe=dedupe,
        metadata_extraction=meta,
        chunking=chunking,
        indexing=indexing,
        ranking=ranking,
        packs=packs,
    )
