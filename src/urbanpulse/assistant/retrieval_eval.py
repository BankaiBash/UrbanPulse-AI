"""M10.4 — Retrieval quality evaluation harness (Precision@K, Recall@K, MRR)."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from urbanpulse.assistant.retrieval import KnowledgeRetriever, _strategy_mode
from urbanpulse.assistant.retrieval_schemas import (
    EvalQueryItem,
    RetrievalEvalReport,
    RetrievalStrategy,
    StrategyEvalMetrics,
)

DEFAULT_BENCHMARK_STRATEGIES: tuple[RetrievalStrategy, ...] = (
    RetrievalStrategy.TFIDF_WORD,
    RetrievalStrategy.BM25_LEXICAL,
    RetrievalStrategy.TFIDF_LSA_LATENT,
    RetrievalStrategy.HYBRID_LEXICAL_RERANK,
)


def load_eval_dataset(path: Path) -> list[EvalQueryItem]:
    """Load and validate labeled retrieval evaluation queries from JSON."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not payload:
        raise ValueError("Evaluation dataset JSON must be a non-empty list.")
    return [EvalQueryItem.model_validate(item) for item in payload]


def _precision_at_k(ranked_paths: list[str], expected: set[str], k: int) -> float:
    top = ranked_paths[:k]
    if not top:
        return 0.0
    hits = sum(1 for p in top if p in expected)
    return hits / k


def _recall_at_k(ranked_paths: list[str], expected: set[str], k: int) -> float:
    if not expected:
        return 0.0
    top_unique = set(ranked_paths[:k])
    return len(top_unique & expected) / len(expected)


def evaluate_strategy(
    retriever: KnowledgeRetriever,
    dataset: list[EvalQueryItem],
    strategy: RetrievalStrategy,
    *,
    top_k: int = 5,
) -> StrategyEvalMetrics:
    """Evaluate a single retrieval strategy on the labeled benchmark dataset."""
    positives = [q for q in dataset if not q.is_negative]
    negatives = [q for q in dataset if q.is_negative]

    p1_vals: list[float] = []
    p3_vals: list[float] = []
    p5_vals: list[float] = []
    r1_vals: list[float] = []
    r3_vals: list[float] = []
    r5_vals: list[float] = []
    h1_vals: list[float] = []
    h3_vals: list[float] = []
    h5_vals: list[float] = []
    rr_vals: list[float] = []
    passage_rel_vals: list[float] = []
    latencies: list[float] = []
    cat_rr: dict[str, list[float]] = defaultdict(list)
    missed: list[dict[str, Any]] = []

    for item in positives:
        resp = retriever.search(
            item.query,
            top_k=top_k,
            filters=item.filters,
            strategy=strategy,
        )
        latencies.append(resp.duration_ms)
        ranked_paths = [h.source_path for h in resp.hits]
        expected = set(item.expected_source_paths)

        p1_vals.append(_precision_at_k(ranked_paths, expected, 1))
        p3_vals.append(_precision_at_k(ranked_paths, expected, 3))
        p5_vals.append(_precision_at_k(ranked_paths, expected, 5))
        r1_vals.append(_recall_at_k(ranked_paths, expected, 1))
        r3_vals.append(_recall_at_k(ranked_paths, expected, 3))
        r5_vals.append(_recall_at_k(ranked_paths, expected, 5))
        h1_vals.append(1.0 if (set(ranked_paths[:1]) & expected) else 0.0)
        h3_vals.append(1.0 if (set(ranked_paths[:3]) & expected) else 0.0)
        h5_vals.append(1.0 if (set(ranked_paths[:5]) & expected) else 0.0)

        rr = 0.0
        for rank_idx, path in enumerate(ranked_paths, start=1):
            if path in expected:
                rr = 1.0 / rank_idx
                break
        rr_vals.append(rr)
        cat_rr[item.category].append(rr)

        # Passage relevance@3: expected document hit AND at least one expected keyword in top-3 passage text
        expected_kw = [kw.lower() for kw in item.expected_keywords]
        hit_rel = False
        for hit in resp.hits[:3]:
            if hit.source_path in expected:
                haystack = f"{hit.heading_breadcrumb} {hit.text}".lower()
                if not expected_kw or any(kw in haystack for kw in expected_kw):
                    hit_rel = True
                    break
        passage_rel_vals.append(1.0 if hit_rel else 0.0)

        if rr == 0.0 or not hit_rel:
            missed.append(
                {
                    "query_id": item.query_id,
                    "query": item.query,
                    "expected_source_paths": item.expected_source_paths,
                    "top_3_returned": ranked_paths[:3],
                    "rr": round(rr, 4),
                    "passage_relevant_at_3": hit_rel,
                }
            )

    neg_rejected = 0
    for item in negatives:
        resp = retriever.search(
            item.query,
            top_k=top_k,
            filters=item.filters,
            strategy=strategy,
        )
        latencies.append(resp.duration_ms)
        if resp.returned_hits == 0:
            neg_rejected += 1
        else:
            missed.append(
                {
                    "query_id": item.query_id,
                    "query": item.query,
                    "is_negative": True,
                    "unexpected_hits": [
                        {"source_path": h.source_path, "score": h.score} for h in resp.hits[:3]
                    ],
                }
            )

    mean_fn = lambda vals: round(float(np.mean(vals)), 4) if vals else 0.0  # noqa: E731
    p95 = round(float(np.percentile(latencies, 95)), 2) if latencies else 0.0
    neg_rate = round(neg_rejected / len(negatives), 4) if negatives else 1.0

    return StrategyEvalMetrics(
        strategy=strategy,
        retrieval_mode=_strategy_mode(strategy),
        total_queries=len(dataset),
        positive_queries=len(positives),
        negative_queries=len(negatives),
        precision_at_1=mean_fn(p1_vals),
        precision_at_3=mean_fn(p3_vals),
        precision_at_5=mean_fn(p5_vals),
        recall_at_1=mean_fn(r1_vals),
        recall_at_3=mean_fn(r3_vals),
        recall_at_5=mean_fn(r5_vals),
        hit_rate_at_1=mean_fn(h1_vals),
        hit_rate_at_3=mean_fn(h3_vals),
        hit_rate_at_5=mean_fn(h5_vals),
        mrr=mean_fn(rr_vals),
        passage_relevance_at_3=mean_fn(passage_rel_vals),
        negative_rejection_rate=neg_rate,
        mean_latency_ms=mean_fn(latencies),
        p95_latency_ms=p95,
        per_category_mrr={cat: mean_fn(vals) for cat, vals in sorted(cat_rr.items())},
        missed_queries=missed,
    )


def run_retrieval_benchmark(
    retriever: KnowledgeRetriever,
    dataset: list[EvalQueryItem],
    *,
    dataset_name: str = "m10_4_retrieval_eval_dataset",
    strategies: tuple[RetrievalStrategy, ...] | None = None,
    top_k: int = 5,
) -> RetrievalEvalReport:
    """Compare retrieval strategies on the same corpus and labeled query dataset."""
    chosen = strategies or DEFAULT_BENCHMARK_STRATEGIES
    results = [evaluate_strategy(retriever, dataset, strat, top_k=top_k) for strat in chosen]

    # Prioritize safety (negative rejection), then ranking quality (MRR), passage rel, hit rate, latency
    best = max(
        results,
        key=lambda m: (
            m.negative_rejection_rate,
            m.mrr,
            m.passage_relevance_at_3,
            m.hit_rate_at_5,
            -m.mean_latency_ms,
        ),
    )

    notes = [
        "No dense neural embedding model is installed in the repository runtime; "
        "lexical and latent-lexical (TF-IDF + SVD) strategies are benchmarked honestly.",
        "TFIDF_LSA_LATENT is labeled latent_lexical (not neural semantic retrieval).",
        "SEMANTIC_DENSE requires an external EmbeddingBackend and transparently falls back "
        "to hybrid_lexical_rerank when unavailable.",
    ]

    return RetrievalEvalReport(
        generated_at_utc=datetime.now(UTC).isoformat(),
        dataset_name=dataset_name,
        corpus_sha256=retriever.corpus_sha256,
        indexed_chunks=len(retriever.chunks),
        top_k=top_k,
        embeddings_available=retriever.embeddings_available,
        strategies=results,
        recommended_strategy=best.strategy,
        notes=notes,
    )
