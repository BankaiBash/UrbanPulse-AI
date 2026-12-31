"""Pydantic schemas for M10.4 Retrieval and Search Engine."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class RetrievalStrategy(StrEnum):
    """Supported passage retrieval strategies."""

    TFIDF_WORD = "tfidf_word"
    BM25_LEXICAL = "bm25_lexical"
    TFIDF_LSA_LATENT = "tfidf_lsa_latent"
    HYBRID_LEXICAL_RERANK = "hybrid_lexical_rerank"
    SEMANTIC_DENSE = "semantic_dense"


class RetrievalStatus(StrEnum):
    """Explicit retrieval outcome status."""

    OK = "OK"
    NO_RESULTS = "NO_RESULTS"
    EMPTY_INDEX = "EMPTY_INDEX"
    NO_MATCHING_DOCUMENTS = "NO_MATCHING_DOCUMENTS"


class RetrievalConfig(BaseModel):
    """Configurable parameters for deterministic passage retrieval."""

    strategy: RetrievalStrategy = RetrievalStrategy.HYBRID_LEXICAL_RERANK
    default_top_k: int = Field(default=5, ge=1, le=20)
    max_top_k: int = Field(default=20, ge=1, le=50)
    min_score: float = Field(default=0.08, ge=0.0, le=1.0)
    max_chunks_per_doc: int = Field(default=2, ge=1, le=10)
    dedup_jaccard_threshold: float = Field(default=0.85, ge=0.5, le=1.0)
    min_chunk_chars: int = Field(default=20, ge=1, le=500)
    enable_alias_expansion: bool = True
    tfidf_weight: float = Field(default=0.45, ge=0.0, le=1.0)
    bm25_weight: float = Field(default=0.35, ge=0.0, le=1.0)
    field_boost_weight: float = Field(default=0.20, ge=0.0, le=1.0)
    bm25_k1: float = Field(default=1.5, gt=0.0, le=5.0)
    bm25_b: float = Field(default=0.75, ge=0.0, le=1.0)
    bm25_norm_k: float = Field(default=4.0, gt=0.0, le=50.0)
    lsa_components: int = Field(default=64, ge=2, le=256)
    excerpt_max_chars: int = Field(default=320, ge=80, le=1000)


class RetrievalFilter(BaseModel):
    """Optional metadata filter applied strictly before scoring."""

    module: str | list[str] | None = None
    doc_type: str | list[str] | None = None
    source_type: str | list[str] | None = None
    city_scope: str | list[str] | None = None
    source_paths: list[str] | None = None
    fresh_clone_only: bool = False


class RetrievalHit(BaseModel):
    """Single ranked passage result preserving source identity and provenance."""

    rank: int = Field(ge=1)
    score: float
    score_components: dict[str, float] = Field(default_factory=dict)
    chunk_id: str
    doc_id: str
    source_path: str
    source_type: str
    doc_type: str
    module: str
    city_scope: str
    title: str
    heading_breadcrumb: str
    version: str
    content_sha256: str
    chunk_sha256: str
    fresh_clone_reproducible: bool
    char_count: int = Field(ge=0)
    text: str
    excerpt: str


class RetrievalResponse(BaseModel):
    """Structured retrieval response including honest retrieval-mode metadata."""

    query: str
    normalized_query: str
    expanded_terms: list[str] = Field(default_factory=list)
    status: RetrievalStatus
    requested_strategy: RetrievalStrategy
    executed_strategy: RetrievalStrategy
    retrieval_mode: Literal["lexical_only", "latent_lexical", "semantic_dense"]
    embeddings_available: bool
    fallback_used: bool = False
    warning: str | None = None
    total_index_chunks: int = Field(ge=0)
    candidate_chunks_after_filter: int = Field(ge=0)
    returned_hits: int = Field(ge=0)
    duration_ms: float = Field(ge=0.0)
    corpus_sha256: str = ""
    hits: list[RetrievalHit] = Field(default_factory=list)


class EvalQueryItem(BaseModel):
    """Single labeled query in the M10.4 retrieval evaluation dataset."""

    query_id: str
    query: str
    category: str
    is_negative: bool = False
    expected_source_paths: list[str] = Field(default_factory=list)
    expected_keywords: list[str] = Field(default_factory=list)
    filters: RetrievalFilter | None = None


class StrategyEvalMetrics(BaseModel):
    """Measured retrieval quality metrics for one strategy."""

    strategy: RetrievalStrategy
    retrieval_mode: Literal["lexical_only", "latent_lexical", "semantic_dense"]
    total_queries: int
    positive_queries: int
    negative_queries: int
    precision_at_1: float
    precision_at_3: float
    precision_at_5: float
    recall_at_1: float
    recall_at_3: float
    recall_at_5: float
    hit_rate_at_1: float
    hit_rate_at_3: float
    hit_rate_at_5: float
    mrr: float
    passage_relevance_at_3: float
    negative_rejection_rate: float
    mean_latency_ms: float
    p95_latency_ms: float
    per_category_mrr: dict[str, float] = Field(default_factory=dict)
    missed_queries: list[dict[str, Any]] = Field(default_factory=list)


class RetrievalEvalReport(BaseModel):
    """Comparative evaluation report across multiple retrieval strategies."""

    generated_at_utc: str
    dataset_name: str
    corpus_sha256: str
    indexed_chunks: int
    top_k: int
    embeddings_available: bool
    strategies: list[StrategyEvalMetrics]
    recommended_strategy: RetrievalStrategy
    notes: list[str] = Field(default_factory=list)
