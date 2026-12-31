"""Unit and integration tests for M10.4 Retrieval and Search Engine."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from urbanpulse.assistant.knowledge_prep import run_knowledge_preparation, sha256_text
from urbanpulse.assistant.knowledge_schemas import (
    DocType,
    KnowledgeChunk,
    KnowledgePrepConfig,
    SourceType,
)
from urbanpulse.assistant.retrieval import KnowledgeRetriever
from urbanpulse.assistant.retrieval_eval import load_eval_dataset, run_retrieval_benchmark
from urbanpulse.assistant.retrieval_schemas import (
    RetrievalConfig,
    RetrievalFilter,
    RetrievalStatus,
    RetrievalStrategy,
)
from urbanpulse.common.config import get_repo_root


def _make_chunk(
    idx: int,
    source_path: str,
    title: str,
    breadcrumb: str,
    text: str,
    *,
    module: str = "platform",
    city_scope: str = "platform",
    doc_type: DocType = DocType.GUIDE,
    fresh: bool = True,
) -> KnowledgeChunk:
    c_sha = sha256_text(text)
    chk_sha = sha256_text(f"{breadcrumb}\n{text}")
    return KnowledgeChunk(
        chunk_id=f"{source_path}::c{idx:03d}",
        doc_id=f"doc_{sha256_text(source_path)[:16]}",
        source_path=source_path,
        source_type=SourceType.MARKDOWN_DOC,
        title=title,
        heading_breadcrumb=breadcrumb,
        chunk_index=idx,
        char_count=len(text),
        word_count=len(text.split()),
        module=module,
        city_scope=city_scope,
        doc_type=doc_type,
        version=f"sha256:{c_sha[:12]}",
        content_sha256=c_sha,
        chunk_sha256=chk_sha,
        fresh_clone_reproducible=fresh,
        text=text,
    )


class _MockEmbeddingBackend:
    def is_available(self) -> bool:
        return True

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        vecs: list[list[float]] = []
        for t in texts:
            low = t.lower()
            vecs.append(
                [
                    1.0 if ("flood" in low or "waterlogging" in low or "rain" in low) else 0.0,
                    1.0 if ("transit" in low or "subway" in low or "mta" in low) else 0.0,
                    1.0 if ("traffic" in low or "speed" in low or "highway" in low) else 0.0,
                ]
            )
        return np.asarray(vecs, dtype=np.float64)


def test_passage_provenance_and_metadata_filtering() -> None:
    chunks = [
        _make_chunk(
            0,
            "docs/M5_FLOOD.md",
            "Flood Susceptibility",
            "Flood > Index",
            "Kolkata flood susceptibility uses terrain elevation and slope as a rule-based index.",
            module="M5",
            city_scope="kolkata",
        ),
        _make_chunk(
            0,
            "docs/M7_TRANSIT.md",
            "NYC Transit",
            "Transit > DST",
            "NYC MTA hourly ridership preserves the collapsed daylight saving fallback hour.",
            module="M7",
            city_scope="nyc",
        ),
        _make_chunk(
            0,
            "docs/LOCAL_REPORT.md",
            "Local Eval",
            "Eval > Summary",
            "Local evaluation artifact containing flood terrain sensitivity statistics.",
            module="M5",
            city_scope="kolkata",
            fresh=False,
        ),
    ]
    retriever = KnowledgeRetriever.from_chunks(chunks)

    # Filter by module & fresh_clone_only
    resp = retriever.search(
        "flood terrain",
        filters=RetrievalFilter(module="M5", fresh_clone_only=True),
    )
    assert resp.status == RetrievalStatus.OK
    assert resp.returned_hits == 1
    hit = resp.hits[0]
    assert hit.source_path == "docs/M5_FLOOD.md"
    assert hit.heading_breadcrumb == "Flood > Index"
    assert hit.chunk_id == "docs/M5_FLOOD.md::c000"
    assert hit.content_sha256
    assert hit.excerpt

    # Filter matching zero documents
    empty_flt = retriever.search("flood", filters=RetrievalFilter(module="M99"))
    assert empty_flt.status == RetrievalStatus.NO_MATCHING_DOCUMENTS
    assert empty_flt.returned_hits == 0


def test_deduplication_and_per_doc_cap() -> None:
    text = (
        "Kolkata air quality monitoring stations measure PM2.5 and PM10 concentrations "
        "validated against CAMS reanalysis grids over January through March 2025."
    )
    chunks = [
        _make_chunk(0, "docs/AQ.md", "AQ", "AQ > Intro", text, module="M4", city_scope="kolkata"),
        _make_chunk(1, "docs/AQ.md", "AQ", "AQ > Copy", text, module="M4", city_scope="kolkata"),
        _make_chunk(
            2,
            "docs/AQ.md",
            "AQ",
            "AQ > Extra",
            "CAMS PM2.5 validation across thirteen stations shows spatial resolution bias.",
            module="M4",
            city_scope="kolkata",
        ),
        _make_chunk(
            3,
            "docs/AQ.md",
            "AQ",
            "AQ > Third",
            "Additional CAMS PM2.5 station note for Kolkata hourly air quality forecasting.",
            module="M4",
            city_scope="kolkata",
        ),
    ]
    retriever = KnowledgeRetriever.from_chunks(
        chunks,
        config=RetrievalConfig(max_chunks_per_doc=2, dedup_jaccard_threshold=0.85),
    )
    resp = retriever.search("Kolkata air quality CAMS PM2.5", top_k=5)
    assert resp.status == RetrievalStatus.OK
    assert resp.returned_hits <= 2
    assert len({h.chunk_id for h in resp.hits}) == resp.returned_hits


def test_empty_index_whitespace_and_irrelevant_queries() -> None:
    empty = KnowledgeRetriever.from_chunks([])
    r_empty = empty.search("Kolkata weather")
    assert r_empty.status == RetrievalStatus.EMPTY_INDEX
    assert r_empty.returned_hits == 0

    missing = KnowledgeRetriever.from_store(Path("nonexistent_store_dir_m10_4"), allow_missing=True)
    assert missing.search("anything").status == RetrievalStatus.EMPTY_INDEX

    retriever = KnowledgeRetriever.from_chunks(
        [
            _make_chunk(
                0,
                "docs/M3.md",
                "METR-LA",
                "Traffic > Sensors",
                "Los Angeles METR-LA highway speed sensors recorded 5-minute traffic speeds in 2012.",
                module="M3",
                city_scope="la",
            )
        ]
    )
    assert retriever.search("   ").status == RetrievalStatus.NO_RESULTS
    assert retriever.search("sourdough bread oven fermentation").status == RetrievalStatus.NO_RESULTS


def test_semantic_dense_fallback_and_mock_backend() -> None:
    chunks = [
        _make_chunk(0, "docs/F.md", "Flood", "Flood", "Kolkata waterlogging and rain terrain score."),
        _make_chunk(0, "docs/T.md", "Transit", "Transit", "NYC subway MTA station ridership forecast."),
    ]
    # No embedding backend -> honest fallback to lexical hybrid
    no_emb = KnowledgeRetriever.from_chunks(chunks)
    r_fb = no_emb.search("waterlogging", strategy=RetrievalStrategy.SEMANTIC_DENSE)
    assert r_fb.requested_strategy == RetrievalStrategy.SEMANTIC_DENSE
    assert r_fb.executed_strategy == RetrievalStrategy.HYBRID_LEXICAL_RERANK
    assert r_fb.retrieval_mode == "lexical_only"
    assert r_fb.embeddings_available is False
    assert r_fb.fallback_used is True
    assert r_fb.warning is not None
    assert r_fb.returned_hits >= 1

    # With mock embedding backend -> genuine dense vector execution
    with_emb = KnowledgeRetriever.from_chunks(chunks, embedding_backend=_MockEmbeddingBackend())
    r_dense = with_emb.search("flood risk", strategy=RetrievalStrategy.SEMANTIC_DENSE)
    assert r_dense.requested_strategy == RetrievalStrategy.SEMANTIC_DENSE
    assert r_dense.executed_strategy == RetrievalStrategy.SEMANTIC_DENSE
    assert r_dense.retrieval_mode == "semantic_dense"
    assert r_dense.embeddings_available is True
    assert r_dense.fallback_used is False
    assert r_dense.hits[0].source_path == "docs/F.md"


def test_deterministic_ranking_and_top_k_clamping() -> None:
    topics = [
        "temperature anomalies and monsoon rainfall trends",
        "humidity profiles and dewpoint diagnostics",
        "wind speed gusts and surface pressure curves",
        "solar radiation seasonality and thermal comfort",
        "precipitation intensity and dry spell duration",
        "hourly diurnal variability and missingness report",
    ]
    chunks = [
        _make_chunk(
            i,
            f"docs/D{i}.md",
            f"Weather Report {i}",
            f"Weather > Section {i}",
            f"Kolkata ERA5 hourly weather analysis covering {topic}.",
        )
        for i, topic in enumerate(topics)
    ]
    chunks.append(
        _make_chunk(
            0,
            "docs/UNRELATED.md",
            "API Guide",
            "API > Health",
            "FastAPI router configuration and request logging middleware.",
        )
    )
    retriever = KnowledgeRetriever.from_chunks(
        chunks,
        config=RetrievalConfig(max_top_k=3),
    )
    r1 = retriever.search("Kolkata weather ERA5", top_k=10)
    r2 = retriever.search("Kolkata weather ERA5", top_k=10)
    assert r1.returned_hits == 3
    assert [(h.chunk_id, h.score) for h in r1.hits] == [(h.chunk_id, h.score) for h in r2.hits]


def test_real_repo_retrieval_benchmark_quality(tmp_path: Path) -> None:
    repo_root = get_repo_root()
    store_dir = repo_root / "data" / "cache" / "assistant"
    if not (store_dir / "knowledge_manifest.json").is_file():
        store_dir = tmp_path / "store"
        run_knowledge_preparation(
            repo_root=repo_root,
            output_dir=store_dir,
            config=KnowledgePrepConfig(include_local_artifacts=False, incremental=False),
        )

    retriever = KnowledgeRetriever.from_store(store_dir)
    dataset = load_eval_dataset(repo_root / "tests" / "fixtures" / "m10_4_retrieval_eval_dataset.json")
    report = run_retrieval_benchmark(retriever, dataset, top_k=5)

    assert report.embeddings_available is False
    by_strat = {m.strategy: m for m in report.strategies}
    hybrid = by_strat[RetrievalStrategy.HYBRID_LEXICAL_RERANK]

    assert hybrid.mrr >= 0.75
    assert hybrid.hit_rate_at_5 >= 0.85
    assert hybrid.passage_relevance_at_3 >= 0.80
    assert hybrid.negative_rejection_rate == 1.0
    assert report.recommended_strategy == RetrievalStrategy.HYBRID_LEXICAL_RERANK
    assert hybrid.retrieval_mode == "lexical_only"
    assert by_strat[RetrievalStrategy.TFIDF_LSA_LATENT].retrieval_mode == "latent_lexical"
