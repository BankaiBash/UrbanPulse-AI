"""Pydantic schemas for M10.3 Data and Knowledge Preparation."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class SourceType(StrEnum):
    """Supported controlled knowledge source categories."""

    MARKDOWN_DOC = "MARKDOWN_DOC"
    CITY_CONFIG = "CITY_CONFIG"
    CAPABILITY_CATALOG = "CAPABILITY_CATALOG"
    MODEL_METADATA = "MODEL_METADATA"
    EVALUATION_REPORT = "EVALUATION_REPORT"


class DocType(StrEnum):
    """Normalized document classification for metadata filtering."""

    README = "readme"
    API_REFERENCE = "api"
    AUDIT = "audit"
    SPECIFICATION = "spec"
    ARCHITECTURE = "architecture"
    MODULE_DOC = "module"
    ROADMAP = "roadmap"
    REPORT = "report"
    CITY_CONFIG = "city_config"
    CAPABILITY_CATALOG = "capability_catalog"
    MODEL_REGISTRY = "model_registry"
    EVALUATION_REPORT = "evaluation_report"
    GUIDE = "guide"


class IngestionStatus(StrEnum):
    """Per-document ingestion outcome recorded in the knowledge manifest."""

    INDEXED = "INDEXED"
    UNCHANGED = "UNCHANGED"
    UPDATED = "UPDATED"
    DUPLICATE_SKIPPED = "DUPLICATE_SKIPPED"
    EMPTY_SKIPPED = "EMPTY_SKIPPED"
    MALFORMED_SKIPPED = "MALFORMED_SKIPPED"
    SECRET_REJECTED = "SECRET_REJECTED"
    DENYLISTED_SKIPPED = "DENYLISTED_SKIPPED"
    REMOVED = "REMOVED"


class KnowledgePrepConfig(BaseModel):
    """Configuration controlling deterministic, incremental knowledge preparation."""

    include_local_artifacts: bool = True
    incremental: bool = True
    target_chunk_chars: int = Field(default=700, ge=100, le=4000)
    max_chunk_chars: int = Field(default=1200, ge=200, le=8000)
    max_json_bytes: int = Field(default=524_288, ge=1024, le=10_485_760)
    max_json_list_items: int = Field(default=25, ge=1, le=200)
    chunker_version: str = "m10_3_v1"
    exclude_paths: tuple[str, ...] = ()


class KnowledgeDocument(BaseModel):
    """Document-level provenance and ingestion record."""

    doc_id: str
    source_path: str
    source_type: SourceType
    title: str
    module: str
    city_scope: str
    doc_type: DocType
    version: str
    revision: int = Field(default=1, ge=1)
    content_sha256: str
    normalized_chars: int = Field(default=0, ge=0)
    chunk_count: int = Field(default=0, ge=0)
    fresh_clone_reproducible: bool
    status: IngestionStatus
    duplicate_of: str | None = None
    skip_reason: str | None = None


class KnowledgeChunk(BaseModel):
    """Section-aware normalized chunk ready for retrieval indexing."""

    chunk_id: str
    doc_id: str
    source_path: str
    source_type: SourceType
    title: str
    heading_breadcrumb: str
    chunk_index: int = Field(ge=0)
    char_count: int = Field(ge=0)
    word_count: int = Field(ge=0)
    module: str
    city_scope: str
    doc_type: DocType
    version: str
    content_sha256: str
    chunk_sha256: str
    fresh_clone_reproducible: bool
    text: str


class KnowledgeManifest(BaseModel):
    """Reproducible corpus manifest persisted alongside knowledge Parquet tables."""

    schema_version: str = "1.0.0"
    chunker_version: str
    generated_at_utc: str
    fresh_clone_only: bool
    incremental: bool
    corpus_sha256: str
    total_candidates: int = Field(ge=0)
    indexed_documents: int = Field(ge=0)
    total_chunks: int = Field(ge=0)
    status_counts: dict[str, int] = Field(default_factory=dict)
    source_type_counts: dict[str, int] = Field(default_factory=dict)
    documents: list[KnowledgeDocument] = Field(default_factory=list)


class KnowledgePrepReport(BaseModel):
    """Compact summary report for an M10.3 knowledge preparation run."""

    chunker_version: str
    generated_at_utc: str
    fresh_clone_only: bool
    incremental: bool
    corpus_sha256: str
    total_candidates: int
    indexed_documents: int
    total_chunks: int
    status_counts: dict[str, int]
    source_type_counts: dict[str, int]
    output_dir: str
    documents_file: str
    chunks_file: str
    manifest_file: str
    invariants: dict[str, bool]
    limitations: list[str]
