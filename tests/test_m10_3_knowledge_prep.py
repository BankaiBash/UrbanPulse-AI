"""Tests for M10.3 controlled, deterministic, incremental knowledge preparation."""

from __future__ import annotations

from pathlib import Path

from urbanpulse.assistant.knowledge_prep import (
    chunk_markdown,
    detect_secret_pattern,
    is_denylisted_path,
    load_knowledge_store,
    normalize_text,
    run_knowledge_preparation,
)
from urbanpulse.assistant.knowledge_schemas import (
    IngestionStatus,
    KnowledgePrepConfig,
    SourceType,
)
from urbanpulse.common.config import get_repo_root


def test_real_repo_full_and_fresh_clone_ingestion(tmp_path: Path) -> None:
    repo_root = get_repo_root()

    full_out = tmp_path / "full"
    full_report = run_knowledge_preparation(
        repo_root=repo_root,
        output_dir=full_out,
        config=KnowledgePrepConfig(include_local_artifacts=True, incremental=False),
    )
    assert full_report.indexed_documents > 100
    assert full_report.total_chunks > 500
    assert all(full_report.invariants.values())
    assert full_report.status_counts.get(IngestionStatus.SECRET_REJECTED.value, 0) == 0

    manifest, chunks = load_knowledge_store(full_out)
    indexed_paths = {
        doc.source_path
        for doc in manifest.documents
        if doc.status in {IngestionStatus.INDEXED, IngestionStatus.UNCHANGED, IngestionStatus.UPDATED}
    }
    for expected in (
        "README.md",
        "docs/API_REFERENCE.md",
        "docs/M7_2_DST_RESOLUTION.md",
        "docs/M10_1_FEASIBILITY_REPORT.md",
        "docs/M10_2_SYSTEM_SPECIFICATION.md",
        "configs/cities/kolkata.yaml",
        "catalog/supported_capabilities.md",
        "catalog/dataset_coverage_and_freshness.md",
    ):
        assert expected in indexed_paths

    # Path hygiene: strictly repo-relative POSIX paths
    for chk in chunks:
        assert not chk.source_path.startswith("/")
        assert ":/" not in chk.source_path
        assert "\\" not in chk.source_path
        assert chk.chunk_id.startswith(f"{chk.source_path}::c")
        assert chk.heading_breadcrumb

    # Verify fresh-clone-only mode skips local gitignored artifacts
    fresh_out = tmp_path / "fresh"
    fresh_report = run_knowledge_preparation(
        repo_root=repo_root,
        output_dir=fresh_out,
        config=KnowledgePrepConfig(include_local_artifacts=False, incremental=False),
    )
    assert fresh_report.fresh_clone_only is True
    assert fresh_report.indexed_documents < full_report.indexed_documents
    assert SourceType.MODEL_METADATA.value not in fresh_report.source_type_counts
    assert SourceType.EVALUATION_REPORT.value not in fresh_report.source_type_counts

    fresh_manifest, _ = load_knowledge_store(fresh_out)
    assert all(
        doc.fresh_clone_reproducible
        for doc in fresh_manifest.documents
        if doc.status == IngestionStatus.INDEXED
    )


def test_deterministic_reproducibility_real_repo(tmp_path: Path) -> None:
    repo_root = get_repo_root()
    out_a = tmp_path / "run_a"
    out_b = tmp_path / "run_b"
    cfg = KnowledgePrepConfig(include_local_artifacts=False, incremental=False)

    report_a = run_knowledge_preparation(repo_root=repo_root, output_dir=out_a, config=cfg)
    report_b = run_knowledge_preparation(repo_root=repo_root, output_dir=out_b, config=cfg)

    assert report_a.corpus_sha256 == report_b.corpus_sha256
    assert report_a.total_chunks == report_b.total_chunks
    assert report_a.indexed_documents == report_b.indexed_documents

    _, chunks_a = load_knowledge_store(out_a)
    _, chunks_b = load_knowledge_store(out_b)
    assert [(c.chunk_id, c.chunk_sha256) for c in chunks_a] == [
        (c.chunk_id, c.chunk_sha256) for c in chunks_b
    ]


def test_incremental_lifecycle_index_unchanged_update_remove(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    docs.mkdir(parents=True)
    out = tmp_path / "store"

    doc_a = docs / "M1_GUIDE.md"
    doc_b = docs / "M2_GUIDE.md"
    doc_a.write_text("# M1 Guide\n\nInitial Kolkata pipeline documentation.\n", encoding="utf-8")
    doc_b.write_text("# M2 Guide\n\nInitial EDA diagnostics documentation.\n", encoding="utf-8")

    # Run 1: initial indexing
    r1 = run_knowledge_preparation(
        repo_root=repo,
        output_dir=out,
        config=KnowledgePrepConfig(include_local_artifacts=False, incremental=True),
    )
    assert r1.status_counts[IngestionStatus.INDEXED.value] == 6  # 4 catalog + 2 docs

    # Run 2: unchanged reuse
    r2 = run_knowledge_preparation(
        repo_root=repo,
        output_dir=out,
        config=KnowledgePrepConfig(include_local_artifacts=False, incremental=True),
    )
    assert r2.status_counts == {IngestionStatus.UNCHANGED.value: 6}
    assert r2.corpus_sha256 == r1.corpus_sha256

    # Run 3: update one document
    doc_a.write_text("# M1 Guide\n\nUpdated Kolkata pipeline with ERA5 checks.\n", encoding="utf-8")
    r3 = run_knowledge_preparation(
        repo_root=repo,
        output_dir=out,
        config=KnowledgePrepConfig(include_local_artifacts=False, incremental=True),
    )
    assert r3.status_counts[IngestionStatus.UPDATED.value] == 1
    assert r3.status_counts[IngestionStatus.UNCHANGED.value] == 5
    m3, _ = load_knowledge_store(out)
    updated_doc = next(d for d in m3.documents if d.source_path == "docs/M1_GUIDE.md")
    assert updated_doc.revision == 2

    # Run 4: delete one document
    doc_b.unlink()
    r4 = run_knowledge_preparation(
        repo_root=repo,
        output_dir=out,
        config=KnowledgePrepConfig(include_local_artifacts=False, incremental=True),
    )
    assert r4.status_counts[IngestionStatus.REMOVED.value] == 1
    m4, chunks4 = load_knowledge_store(out)
    assert all(c.source_path != "docs/M2_GUIDE.md" for c in chunks4)
    removed_doc = next(d for d in m4.documents if d.source_path == "docs/M2_GUIDE.md")
    assert removed_doc.status == IngestionStatus.REMOVED
    assert removed_doc.chunk_count == 0


def test_deduplication_empty_and_malformed_handling(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    docs = repo / "docs"
    cities = repo / "configs" / "cities"
    reports = repo / "artifacts" / "reports"
    docs.mkdir(parents=True)
    cities.mkdir(parents=True)
    reports.mkdir(parents=True)

    # Exact duplicate docs
    shared = "# Shared Spec\n\nIdentical deterministic specification content.\n"
    (docs / "A_ORIGINAL.md").write_text(shared, encoding="utf-8")
    (docs / "B_COPY.md").write_text(shared.replace("\n", "\r\n"), encoding="utf-8")

    # Empty whitespace-only doc
    (docs / "C_EMPTY.md").write_text("   \n\n\t  \n", encoding="utf-8")

    # Malformed UTF-8 bytes
    (docs / "D_BAD_UTF8.md").write_bytes(b"\xff\xfe\x00\x01invalid")

    # Invalid YAML city config
    (cities / "broken.yaml").write_text("city_id: [unclosed\n", encoding="utf-8")

    # Corrupt JSON report
    (reports / "broken.json").write_text("{bad json", encoding="utf-8")

    # Oversized JSON report
    (reports / "huge.json").write_text('{"payload": "' + ("x" * 2048) + '"}', encoding="utf-8")

    out = tmp_path / "store"
    report = run_knowledge_preparation(
        repo_root=repo,
        output_dir=out,
        config=KnowledgePrepConfig(
            include_local_artifacts=True,
            incremental=False,
            max_json_bytes=1024,
        ),
    )
    manifest, chunks = load_knowledge_store(out)
    by_path = {d.source_path: d for d in manifest.documents}

    assert by_path["docs/A_ORIGINAL.md"].status == IngestionStatus.INDEXED
    assert by_path["docs/B_COPY.md"].status == IngestionStatus.DUPLICATE_SKIPPED
    assert by_path["docs/B_COPY.md"].duplicate_of == "docs/A_ORIGINAL.md"
    assert by_path["docs/C_EMPTY.md"].status == IngestionStatus.EMPTY_SKIPPED
    assert by_path["docs/D_BAD_UTF8.md"].status == IngestionStatus.MALFORMED_SKIPPED
    assert by_path["configs/cities/broken.yaml"].status == IngestionStatus.MALFORMED_SKIPPED
    assert by_path["artifacts/reports/broken.json"].status == IngestionStatus.MALFORMED_SKIPPED
    assert by_path["artifacts/reports/huge.json"].status == IngestionStatus.MALFORMED_SKIPPED

    assert report.status_counts[IngestionStatus.DUPLICATE_SKIPPED.value] == 1
    assert all(c.source_path != "docs/B_COPY.md" for c in chunks)


def test_security_denylist_and_secret_rejection(tmp_path: Path) -> None:
    assert is_denylisted_path(".env") is not None
    assert is_denylisted_path(".env.local") is not None
    assert is_denylisted_path("secrets/private.key") is not None
    assert is_denylisted_path("data/curated/sample.parquet") is not None
    assert is_denylisted_path("data/warehouses/urbanpulse.duckdb") is not None
    assert is_denylisted_path("../outside.md") is not None
    assert is_denylisted_path("C:/Windows/win.ini") is not None
    assert is_denylisted_path("docs/M10_1_FEASIBILITY_REPORT.md") is None

    # Synthetic realistic secret patterns rejected; placeholders allowed
    fake_sk = "sk-" + ("A1b2C3d4" * 4)
    assert detect_secret_pattern(f"token = {fake_sk}") == "openai_style_key"
    assert detect_secret_pattern("-----BEGIN RSA PRIVATE KEY-----\nabc") == "private_key_block"
    assert detect_secret_pattern("OPENAQ_API_KEY=your_openaq_key_placeholder_value") is None
    assert detect_secret_pattern("URBANPULSE_LLM_API_KEY=<insert_key_here>") is None

    repo = tmp_path / "repo"
    docs = repo / "docs"
    docs.mkdir(parents=True)
    (docs / "SAFE.md").write_text(
        "# Setup\n\nSet `OPENAQ_API_KEY=your_openaq_api_key_here` in `.env`.\n",
        encoding="utf-8",
    )
    (docs / "LEAK.md").write_text(
        f"# Accidentally Leaked\n\nkey: {fake_sk}\n",
        encoding="utf-8",
    )

    out = tmp_path / "store"
    run_knowledge_preparation(
        repo_root=repo,
        output_dir=out,
        config=KnowledgePrepConfig(include_local_artifacts=False, incremental=False),
    )
    manifest, chunks = load_knowledge_store(out)
    by_path = {d.source_path: d for d in manifest.documents}
    assert by_path["docs/SAFE.md"].status == IngestionStatus.INDEXED
    assert by_path["docs/LEAK.md"].status == IngestionStatus.SECRET_REJECTED
    assert all(fake_sk not in c.text for c in chunks)


def test_markdown_normalization_and_chunker_invariants() -> None:
    raw = "\ufeff# Title\r\n\r\n\r\n\r\n## Section A  \r\n\r\n```python\ndef f():\r\n    return 1\r\n```\r\n\r\n"
    norm = normalize_text(raw)
    assert "\r" not in norm
    assert "\ufeff" not in norm
    assert "\n\n\n" not in norm

    # Preserve fenced code block intact and preserve heading breadcrumbs
    doc = (
        "# Root\n\nIntro text.\n\n"
        "## Child\n\n"
        "```python\n" + "\n".join(f"x_{i} = {i}" for i in range(40)) + "\n```\n\n"
        "### Grandchild\n\n" + ("word " * 450)
    )
    pairs = chunk_markdown(doc, "Root", target_chars=300, max_chars=500)
    assert any("Root > Child" == bc and "```python" in txt and "x_39 = 39" in txt for bc, txt in pairs)
    for bc, txt in pairs:
        if "```python" not in txt:
            assert len(txt) <= 500
        assert bc
