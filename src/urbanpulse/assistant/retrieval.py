"""M10.4 — Deterministic passage retrieval engine with honest strategy disclosures."""

from __future__ import annotations

import math
import re
import time
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Literal, Protocol

import numpy as np
from scipy import sparse
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize as l2_normalize

from urbanpulse.assistant.knowledge_prep import load_knowledge_store
from urbanpulse.assistant.knowledge_schemas import KnowledgeChunk
from urbanpulse.assistant.retrieval_schemas import (
    RetrievalConfig,
    RetrievalFilter,
    RetrievalHit,
    RetrievalResponse,
    RetrievalStatus,
    RetrievalStrategy,
)

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_.\-]*")

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "their",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
        "would",
    }
)

_DOMAIN_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("pm2.5", ("pm25", "pm2_5")),
    ("pm25", ("pm2.5", "pm2_5")),
    ("waterlogging", ("flood", "susceptibility")),
    ("crash", ("accident", "road_risk")),
    ("accidents", ("accident", "road", "exposure")),
    ("shap", ("explainability", "xai", "attribution")),
    ("what-if", ("scenario", "sensitivity", "simulation")),
    ("dst", ("daylight", "fallback", "2026-11-01")),
    ("metr-la", ("traffic", "los_angeles")),
    ("mta", ("nyc", "transit", "ridership")),
    ("openaq", ("ground_truth", "validation")),
    ("cams", ("reanalysis", "kolkata_air_quality_cams")),
    ("geojson", ("geospatial", "ward")),
)


class EmbeddingBackend(Protocol):
    """Optional external dense-embedding backend interface."""

    def is_available(self) -> bool: ...

    def embed_texts(self, texts: list[str]) -> np.ndarray: ...


def normalize_query(query: str) -> str:
    """Deterministically normalize user query text."""
    text = unicodedata.normalize("NFC", query or "")
    text = re.sub(r"\s+", " ", text.strip())
    return text.lower()


def tokenize(text: str) -> list[str]:
    """Extract lowercase lexical tokens excluding basic stopwords."""
    raw = _TOKEN_RE.findall(text.lower())
    out: list[str] = []
    for tok in raw:
        cleaned = tok.strip("._-")
        if len(cleaned) >= 2 and cleaned not in _STOPWORDS:
            out.append(cleaned)
    return out


def expand_query_aliases(normalized_query: str) -> list[str]:
    """Return deterministic domain alias terms for known UrbanPulse terminology."""
    present = set(tokenize(normalized_query))
    expanded: list[str] = []
    seen: set[str] = set(present)
    for trigger, aliases in _DOMAIN_ALIASES:
        if trigger in normalized_query or trigger in present:
            for alias in aliases:
                if alias not in seen:
                    expanded.append(alias)
                    seen.add(alias)
    return expanded


def _build_excerpt(text: str, max_chars: int) -> str:
    flat = re.sub(r"\s+", " ", text.strip())
    if len(flat) <= max_chars:
        return flat
    cut = flat.rfind(" ", 0, max_chars)
    if cut < max_chars // 2:
        cut = max_chars
    return flat[:cut].rstrip(" ,;:") + "..."


def _as_lower_set(value: str | list[str] | None) -> set[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip().lower()
        return {cleaned} if cleaned else None
    cleaned_set = {v.strip().lower() for v in value if v and v.strip()}
    return cleaned_set or None


def _jaccard_similarity(tokens_a: set[str], tokens_b: set[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    union = len(tokens_a | tokens_b)
    return (len(tokens_a & tokens_b) / union) if union else 0.0


def _strategy_mode(
    strategy: RetrievalStrategy,
) -> Literal["lexical_only", "latent_lexical", "semantic_dense"]:
    if strategy == RetrievalStrategy.SEMANTIC_DENSE:
        return "semantic_dense"
    if strategy == RetrievalStrategy.TFIDF_LSA_LATENT:
        return "latent_lexical"
    return "lexical_only"


class KnowledgeRetriever:
    """Deterministic, metadata-filterable passage retriever over M10.3 chunks."""

    def __init__(
        self,
        chunks: list[KnowledgeChunk],
        *,
        config: RetrievalConfig | None = None,
        corpus_sha256: str = "",
        embedding_backend: EmbeddingBackend | None = None,
    ) -> None:
        self.config = config or RetrievalConfig()
        self.corpus_sha256 = corpus_sha256
        self._embedding_backend = embedding_backend

        # Deterministic ordering and noise filtering (< min_chunk_chars dropped)
        filtered = [c for c in chunks if c.char_count >= self.config.min_chunk_chars and c.text.strip()]
        filtered.sort(key=lambda c: (c.source_path, c.chunk_index))
        self.chunks: list[KnowledgeChunk] = filtered

        self._tfidf_vectorizer: TfidfVectorizer | None = None
        self._tfidf_matrix: sparse.csr_matrix | None = None
        self._lsa_svd: TruncatedSVD | None = None
        self._lsa_matrix: np.ndarray | None = None
        self._dense_matrix: np.ndarray | None = None

        # BM25 structures
        self._doc_tokens: list[list[str]] = []
        self._doc_token_sets: list[set[str]] = []
        self._field_token_sets: list[set[str]] = []
        self._doc_tf: list[Counter[str]] = []
        self._doc_len: np.ndarray = np.zeros(0, dtype=np.float64)
        self._avg_doc_len: float = 0.0
        self._idf: dict[str, float] = {}

        if self.chunks:
            self._build_lexical_indexes()

    @classmethod
    def from_chunks(
        cls,
        chunks: list[KnowledgeChunk],
        *,
        config: RetrievalConfig | None = None,
        corpus_sha256: str = "",
        embedding_backend: EmbeddingBackend | None = None,
    ) -> KnowledgeRetriever:
        return cls(
            chunks,
            config=config,
            corpus_sha256=corpus_sha256,
            embedding_backend=embedding_backend,
        )

    @classmethod
    def from_store(
        cls,
        output_dir: Path | None = None,
        *,
        config: RetrievalConfig | None = None,
        embedding_backend: EmbeddingBackend | None = None,
        allow_missing: bool = False,
    ) -> KnowledgeRetriever:
        """Load retriever directly from the persisted M10.3 knowledge store."""
        try:
            manifest, chunks = load_knowledge_store(output_dir)
            return cls(
                chunks,
                config=config,
                corpus_sha256=manifest.corpus_sha256,
                embedding_backend=embedding_backend,
            )
        except FileNotFoundError:
            if allow_missing:
                return cls([], config=config, corpus_sha256="", embedding_backend=embedding_backend)
            raise

    @property
    def embeddings_available(self) -> bool:
        if self._embedding_backend is None:
            return False
        try:
            return bool(self._embedding_backend.is_available())
        except Exception:
            return False

    def _build_lexical_indexes(self) -> None:
        combined_texts = [
            f"{c.title}\n{c.heading_breadcrumb}\n{Path(c.source_path).stem.replace('_', ' ')}\n{c.text}"
            for c in self.chunks
        ]

        # 1. TF-IDF word/bigram index
        try:
            vectorizer = TfidfVectorizer(
                ngram_range=(1, 2),
                sublinear_tf=True,
                min_df=1,
                max_df=0.95,
                stop_words="english",
            )
            matrix = vectorizer.fit_transform(combined_texts)
            self._tfidf_vectorizer = vectorizer
            self._tfidf_matrix = matrix.tocsr()
        except ValueError:
            self._tfidf_vectorizer = None
            self._tfidf_matrix = None

        # 2. Optional latent lexical (LSA/SVD) representation over TF-IDF
        if self._tfidf_matrix is not None:
            n_docs, n_terms = self._tfidf_matrix.shape
            n_comp = min(self.config.lsa_components, n_docs - 1, n_terms - 1)
            if n_comp >= 2:
                svd = TruncatedSVD(n_components=n_comp, random_state=42)
                reduced = svd.fit_transform(self._tfidf_matrix)
                self._lsa_svd = svd
                self._lsa_matrix = np.asarray(l2_normalize(reduced, norm="l2"), dtype=np.float64)

        # 3. BM25 lexical index + field token sets for deterministic reranking
        df_counts: Counter[str] = Counter()
        lengths: list[int] = []
        for chunk, full_text in zip(self.chunks, combined_texts, strict=True):
            toks = tokenize(full_text)
            body_tok_set = set(tokenize(chunk.text))
            field_text = (
                f"{chunk.title} {chunk.heading_breadcrumb} "
                f"{Path(chunk.source_path).stem.replace('_', ' ')}"
            )
            self._doc_tokens.append(toks)
            self._doc_token_sets.append(body_tok_set)
            self._field_token_sets.append(set(tokenize(field_text)))
            tf = Counter(toks)
            self._doc_tf.append(tf)
            lengths.append(len(toks))
            for term in tf:
                df_counts[term] += 1

        n_docs = len(self.chunks)
        self._doc_len = np.asarray(lengths, dtype=np.float64)
        self._avg_doc_len = float(np.mean(self._doc_len)) if n_docs > 0 else 0.0
        self._idf = {
            term: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in df_counts.items()
        }

    def _ensure_dense_matrix(self) -> np.ndarray | None:
        if not self.chunks or not self.embeddings_available:
            return None
        if self._dense_matrix is None:
            assert self._embedding_backend is not None
            texts = [f"{c.title}\n{c.heading_breadcrumb}\n{c.text}" for c in self.chunks]
            raw = np.asarray(self._embedding_backend.embed_texts(texts), dtype=np.float64)
            if raw.ndim != 2 or raw.shape[0] != len(self.chunks):
                raise ValueError("Embedding backend returned invalid matrix shape.")
            self._dense_matrix = np.asarray(l2_normalize(raw, norm="l2"), dtype=np.float64)
        return self._dense_matrix

    def _filter_indices(self, filters: RetrievalFilter | None) -> list[int]:
        if filters is None:
            return list(range(len(self.chunks)))
        mod_set = _as_lower_set(filters.module)
        dt_set = _as_lower_set(filters.doc_type)
        st_set = _as_lower_set(filters.source_type)
        cs_set = _as_lower_set(filters.city_scope)
        sp_set = (
            {p.replace("\\", "/").strip() for p in filters.source_paths if p.strip()}
            if filters.source_paths
            else None
        )
        matched: list[int] = []
        for idx, c in enumerate(self.chunks):
            if filters.fresh_clone_only and not c.fresh_clone_reproducible:
                continue
            if mod_set is not None and c.module.lower() not in mod_set:
                continue
            if dt_set is not None and c.doc_type.value.lower() not in dt_set:
                continue
            if st_set is not None and c.source_type.value.lower() not in st_set:
                continue
            if cs_set is not None and c.city_scope.lower() not in cs_set:
                continue
            if sp_set is not None and c.source_path not in sp_set:
                continue
            matched.append(idx)
        return matched

    def _score_tfidf(self, query_text: str, indices: list[int]) -> np.ndarray:
        if self._tfidf_vectorizer is None or self._tfidf_matrix is None:
            return np.zeros(len(indices), dtype=np.float64)
        q_vec = self._tfidf_vectorizer.transform([query_text])
        sub = self._tfidf_matrix[indices]
        scores = (sub @ q_vec.T).toarray().ravel()
        return np.asarray(scores, dtype=np.float64)

    def _score_bm25(self, query_tokens: list[str], indices: list[int]) -> np.ndarray:
        if not query_tokens or self._avg_doc_len <= 0.0:
            return np.zeros(len(indices), dtype=np.float64)
        unique_terms = list(dict.fromkeys(query_tokens))
        k1 = self.config.bm25_k1
        b = self.config.bm25_b
        out = np.zeros(len(indices), dtype=np.float64)
        for pos, idx in enumerate(indices):
            tf_map = self._doc_tf[idx]
            dl = self._doc_len[idx]
            denom_base = k1 * (1.0 - b + b * (dl / self._avg_doc_len))
            score = 0.0
            for term in unique_terms:
                tf = tf_map.get(term, 0)
                if tf > 0:
                    idf = self._idf.get(term, 0.0)
                    score += idf * ((tf * (k1 + 1.0)) / (tf + denom_base))
            out[pos] = score / (score + self.config.bm25_norm_k) if score > 0.0 else 0.0
        return out

    def _score_field_overlap(self, base_tokens: list[str], indices: list[int]) -> np.ndarray:
        if not base_tokens:
            return np.zeros(len(indices), dtype=np.float64)
        q_set = set(base_tokens)
        out = np.zeros(len(indices), dtype=np.float64)
        for pos, idx in enumerate(indices):
            hits = len(q_set & self._field_token_sets[idx])
            if hits > 0:
                out[pos] = hits / len(q_set)
        return out

    def _score_lsa(self, query_text: str, indices: list[int], tfidf_raw: np.ndarray) -> np.ndarray:
        if self._lsa_svd is None or self._lsa_matrix is None or self._tfidf_vectorizer is None:
            return tfidf_raw
        q_tfidf = self._tfidf_vectorizer.transform([query_text])
        q_lsa = l2_normalize(self._lsa_svd.transform(q_tfidf), norm="l2").ravel()
        sims = self._lsa_matrix[indices] @ q_lsa
        # Guard against pure random LSA alignment when zero lexical terms exist
        sims = np.where(tfidf_raw > 0.0, np.maximum(sims, 0.0), 0.0)
        return np.asarray(sims, dtype=np.float64)

    def _score_dense(self, query_text: str, indices: list[int]) -> np.ndarray:
        dense_matrix = self._ensure_dense_matrix()
        assert dense_matrix is not None and self._embedding_backend is not None
        q_raw = np.asarray(self._embedding_backend.embed_texts([query_text]), dtype=np.float64)
        if q_raw.ndim != 2 or q_raw.shape[0] != 1:
            raise ValueError("Embedding backend returned invalid query vector shape.")
        q_vec = l2_normalize(q_raw, norm="l2").ravel()
        return np.asarray(dense_matrix[indices] @ q_vec, dtype=np.float64)

    def search(
        self,
        query: str,
        *,
        top_k: int | None = None,
        filters: RetrievalFilter | None = None,
        strategy: RetrievalStrategy | None = None,
        min_score: float | None = None,
    ) -> RetrievalResponse:
        """Search indexed passages with metadata filtering, deduplication, and provenance."""
        t0 = time.perf_counter()
        requested = strategy or self.config.strategy
        executed = requested
        fallback_used = False
        warning: str | None = None
        emb_available = self.embeddings_available

        norm_q = normalize_query(query)
        effective_top_k = max(1, min(top_k or self.config.default_top_k, self.config.max_top_k))
        threshold = self.config.min_score if min_score is None else max(0.0, min(1.0, min_score))

        # Check embedding availability honestly before scoring
        if requested == RetrievalStrategy.SEMANTIC_DENSE and not emb_available:
            executed = RetrievalStrategy.HYBRID_LEXICAL_RERANK
            fallback_used = True
            warning = (
                "Semantic dense embeddings are not configured or unavailable; "
                "falling back transparently to hybrid_lexical_rerank (lexical_only)."
            )

        if not self.chunks:
            return RetrievalResponse(
                query=query,
                normalized_query=norm_q,
                status=RetrievalStatus.EMPTY_INDEX,
                requested_strategy=requested,
                executed_strategy=executed,
                retrieval_mode=_strategy_mode(executed),
                embeddings_available=emb_available,
                fallback_used=fallback_used,
                warning=warning or "Knowledge index is empty; no chunks available.",
                total_index_chunks=0,
                candidate_chunks_after_filter=0,
                returned_hits=0,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                corpus_sha256=self.corpus_sha256,
                hits=[],
            )

        if not norm_q:
            return RetrievalResponse(
                query=query,
                normalized_query=norm_q,
                status=RetrievalStatus.NO_RESULTS,
                requested_strategy=requested,
                executed_strategy=executed,
                retrieval_mode=_strategy_mode(executed),
                embeddings_available=emb_available,
                fallback_used=fallback_used,
                warning=warning,
                total_index_chunks=len(self.chunks),
                candidate_chunks_after_filter=0,
                returned_hits=0,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                corpus_sha256=self.corpus_sha256,
                hits=[],
            )

        candidate_indices = self._filter_indices(filters)
        if not candidate_indices:
            return RetrievalResponse(
                query=query,
                normalized_query=norm_q,
                status=RetrievalStatus.NO_MATCHING_DOCUMENTS,
                requested_strategy=requested,
                executed_strategy=executed,
                retrieval_mode=_strategy_mode(executed),
                embeddings_available=emb_available,
                fallback_used=fallback_used,
                warning=warning,
                total_index_chunks=len(self.chunks),
                candidate_chunks_after_filter=0,
                returned_hits=0,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                corpus_sha256=self.corpus_sha256,
                hits=[],
            )

        expanded = expand_query_aliases(norm_q) if self.config.enable_alias_expansion else []
        expanded_query_text = f"{norm_q} {' '.join(expanded)}".strip() if expanded else norm_q
        base_tokens = tokenize(norm_q)
        all_tokens = tokenize(expanded_query_text)

        # Execute selected scoring strategy
        scored_rows: list[tuple[float, int, dict[str, float]]] = []
        if executed == RetrievalStrategy.SEMANTIC_DENSE:
            try:
                dense_scores = self._score_dense(norm_q, candidate_indices)
                for pos, idx in enumerate(candidate_indices):
                    sc = float(dense_scores[pos])
                    if sc >= threshold:
                        scored_rows.append((sc, idx, {"dense_cosine": round(sc, 6)}))
            except Exception as exc:
                executed = RetrievalStrategy.HYBRID_LEXICAL_RERANK
                fallback_used = True
                emb_available = False
                warning = (
                    f"Embedding provider failed at runtime ({type(exc).__name__}); "
                    "falling back transparently to hybrid_lexical_rerank (lexical_only)."
                )
        if executed != RetrievalStrategy.SEMANTIC_DENSE:
            tfidf_scores = self._score_tfidf(expanded_query_text, candidate_indices)
            if executed == RetrievalStrategy.TFIDF_WORD:
                for pos, idx in enumerate(candidate_indices):
                    sc = float(tfidf_scores[pos])
                    if sc >= threshold:
                        scored_rows.append((sc, idx, {"tfidf": round(sc, 6)}))
            elif executed == RetrievalStrategy.BM25_LEXICAL:
                bm25_scores = self._score_bm25(all_tokens, candidate_indices)
                for pos, idx in enumerate(candidate_indices):
                    sc = float(bm25_scores[pos])
                    if sc >= threshold:
                        scored_rows.append((sc, idx, {"bm25_norm": round(sc, 6)}))
            elif executed == RetrievalStrategy.TFIDF_LSA_LATENT:
                lsa_scores = self._score_lsa(expanded_query_text, candidate_indices, tfidf_scores)
                for pos, idx in enumerate(candidate_indices):
                    sc = float(lsa_scores[pos])
                    if sc >= threshold:
                        scored_rows.append(
                            (
                                sc,
                                idx,
                                {
                                    "lsa_cosine": round(sc, 6),
                                    "tfidf": round(float(tfidf_scores[pos]), 6),
                                },
                            )
                        )
            else:
                # HYBRID_LEXICAL_RERANK: requires actual lexical overlap (zero noise on OOD queries)
                bm25_scores = self._score_bm25(all_tokens, candidate_indices)
                field_scores = self._score_field_overlap(base_tokens, candidate_indices)
                w_sum = (
                    self.config.tfidf_weight
                    + self.config.bm25_weight
                    + self.config.field_boost_weight
                )
                norm_factor = w_sum if w_sum > 0.0 else 1.0
                for pos, idx in enumerate(candidate_indices):
                    t_sc = float(tfidf_scores[pos])
                    b_sc = float(bm25_scores[pos])
                    f_sc = float(field_scores[pos])
                    if t_sc <= 0.0 and b_sc <= 0.0:
                        continue
                    combined = (
                        self.config.tfidf_weight * t_sc
                        + self.config.bm25_weight * b_sc
                        + self.config.field_boost_weight * f_sc
                    ) / norm_factor
                    if combined >= threshold:
                        scored_rows.append(
                            (
                                combined,
                                idx,
                                {
                                    "tfidf": round(t_sc, 6),
                                    "bm25_norm": round(b_sc, 6),
                                    "field_overlap": round(f_sc, 6),
                                    "combined": round(combined, 6),
                                },
                            )
                        )

        # Exact deterministic tie-breaking
        scored_rows.sort(
            key=lambda item: (-round(item[0], 6), self.chunks[item[1]].source_path, self.chunks[item[1]].chunk_index)
        )

        # Diversity cap per document + near-duplicate Jaccard suppression
        hits: list[RetrievalHit] = []
        per_doc_counts: Counter[str] = Counter()
        accepted_token_sets: list[set[str]] = []

        for score, idx, components in scored_rows:
            if len(hits) >= effective_top_k:
                break
            chunk = self.chunks[idx]
            if per_doc_counts[chunk.source_path] >= self.config.max_chunks_per_doc:
                continue
            tok_set = self._doc_token_sets[idx]
            if any(
                _jaccard_similarity(tok_set, prev_set) >= self.config.dedup_jaccard_threshold
                for prev_set in accepted_token_sets
            ):
                continue

            per_doc_counts[chunk.source_path] += 1
            accepted_token_sets.append(tok_set)
            hits.append(
                RetrievalHit(
                    rank=len(hits) + 1,
                    score=round(score, 6),
                    score_components=components,
                    chunk_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    source_path=chunk.source_path,
                    source_type=chunk.source_type.value,
                    doc_type=chunk.doc_type.value,
                    module=chunk.module,
                    city_scope=chunk.city_scope,
                    title=chunk.title,
                    heading_breadcrumb=chunk.heading_breadcrumb,
                    version=chunk.version,
                    content_sha256=chunk.content_sha256,
                    chunk_sha256=chunk.chunk_sha256,
                    fresh_clone_reproducible=chunk.fresh_clone_reproducible,
                    char_count=chunk.char_count,
                    text=chunk.text,
                    excerpt=_build_excerpt(chunk.text, self.config.excerpt_max_chars),
                )
            )

        status = RetrievalStatus.OK if hits else RetrievalStatus.NO_RESULTS
        return RetrievalResponse(
            query=query,
            normalized_query=norm_q,
            expanded_terms=expanded,
            status=status,
            requested_strategy=requested,
            executed_strategy=executed,
            retrieval_mode=_strategy_mode(executed),
            embeddings_available=emb_available,
            fallback_used=fallback_used,
            warning=warning,
            total_index_chunks=len(self.chunks),
            candidate_chunks_after_filter=len(candidate_indices),
            returned_hits=len(hits),
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            corpus_sha256=self.corpus_sha256,
            hits=hits,
        )
