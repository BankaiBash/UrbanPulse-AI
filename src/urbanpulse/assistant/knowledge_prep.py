"""M10.3 — Controlled, deterministic, incremental knowledge preparation pipeline."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from urbanpulse.assistant.knowledge_catalog import build_builtin_catalog_entries
from urbanpulse.assistant.knowledge_schemas import (
    DocType,
    IngestionStatus,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeManifest,
    KnowledgePrepConfig,
    KnowledgePrepReport,
    SourceType,
)
from urbanpulse.common.config import get_repo_root

DEFAULT_KNOWLEDGE_OUTPUT_DIR = Path("data/cache/assistant")
DEFAULT_KNOWLEDGE_REPORT_PATH = Path("artifacts/reports/assistant/m10_3_knowledge_prep_report.json")

_DOCUMENTS_FILENAME = "knowledge_documents.parquet"
_CHUNKS_FILENAME = "knowledge_chunks.parquet"
_MANIFEST_FILENAME = "knowledge_manifest.json"

_DENYLISTED_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "data",
        "logs",
        "tmp",
        "temp",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "mlruns",
        "mlartifacts",
    }
)

_DENYLISTED_EXTENSIONS = frozenset(
    {
        ".pem",
        ".key",
        ".secret",
        ".parquet",
        ".geoparquet",
        ".duckdb",
        ".sqlite",
        ".sqlite3",
        ".db",
        ".csv",
        ".tif",
        ".tiff",
        ".pbf",
        ".gpkg",
        ".shp",
        ".dbf",
        ".shx",
        ".joblib",
        ".pkl",
        ".onnx",
        ".log",
    }
)

_PLACEHOLDER_MARKERS = (
    "your_",
    "your-",
    "example",
    "placeholder",
    "redacted",
    "dummy",
    "sample",
    "replace",
    "xxxx",
    "0000",
    "changeme",
    "insert_",
    "<",
    ">",
)

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("openai_style_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("github_pat", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
)

_ENV_SECRET_ASSIGNMENT_RE = re.compile(
    r"\b(OPENAQ_API_KEY|URBANPULSE_LLM_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|GEMINI_API_KEY)"
    r"\s*=\s*[\"']?([A-Za-z0-9_\-\.]{16,})[\"']?"
)

_HEADING_RE = re.compile(r"^(#{1,4})\s+(.*?)\s*$")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_MODULE_RE = re.compile(r"\b(?:m|module[_\s-]?)(10|[0-9])(?:[._](\d+))?\b", re.IGNORECASE)
_VERSION_RE = re.compile(r"\b(?:schema[_\s-]*version|version)\s*[:=]\s*[\"']?(v?\d+\.\d+(?:\.\d+)?)", re.IGNORECASE)


@dataclass(frozen=True)
class _Candidate:
    source_path: str
    source_type: SourceType
    fresh_clone_reproducible: bool
    file_path: Path | None = None
    builtin_content: str | None = None
    builtin_title: str | None = None
    builtin_module: str | None = None
    builtin_city_scope: str | None = None
    builtin_doc_type: DocType | None = None


def sha256_text(text: str) -> str:
    """Return lowercase hexadecimal SHA-256 digest of UTF-8 encoded text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_text(raw: str) -> str:
    """Deterministically normalize Unicode, line endings, control chars, and whitespace."""
    text = raw.lstrip("\ufeff")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFC", text)
    # Remove ASCII control characters except tab and newline.
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    lines = [line.rstrip() for line in text.split("\n")]
    normalized = "\n".join(lines)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def _is_placeholder(value: str) -> bool:
    lowered = value.lower()
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


def detect_secret_pattern(text: str) -> str | None:
    """Return rule name if likely live secret material is detected, else None."""
    for rule_name, pattern in _SECRET_PATTERNS:
        for match in pattern.finditer(text):
            if not _is_placeholder(match.group(0)):
                return rule_name
    for match in _ENV_SECRET_ASSIGNMENT_RE.finditer(text):
        key_name, value = match.group(1), match.group(2)
        if not _is_placeholder(value):
            return f"env_secret_assignment:{key_name}"
    return None


def is_denylisted_path(rel_path: str) -> str | None:
    """Return rejection reason if a repo-relative path violates knowledge boundaries."""
    posix = rel_path.replace("\\", "/").strip()
    if not posix or posix.startswith("/") or re.match(r"^[A-Za-z]:/", posix):
        return "absolute_path"
    parts = [p for p in posix.split("/") if p]
    if ".." in parts:
        return "path_traversal"
    filename = parts[-1].lower()
    if filename == ".env" or (filename.startswith(".env.") and filename != ".env.example"):
        return "env_file"
    if filename.endswith(".wal") or filename.endswith(".duckdb.tmp"):
        return "database_temp_file"
    for part in parts[:-1]:
        if part.lower() in _DENYLISTED_DIRS:
            return f"denylisted_dir:{part}"
    ext = Path(filename).suffix.lower()
    if ext in _DENYLISTED_EXTENSIONS:
        return f"denylisted_extension:{ext}"
    return None


def _is_within_root(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _extract_markdown_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        match = _HEADING_RE.match(line)
        if match and len(match.group(1)) == 1 and match.group(2).strip():
            return match.group(2).strip()
    return fallback


def infer_module(rel_path: str, title: str = "") -> str:
    """Infer UrbanPulse module identifier (e.g., M1..M10 or platform)."""
    lowered = rel_path.lower()
    if "air_quality" in lowered:
        return "M4"
    if "/flood/" in lowered:
        return "M5"
    if "/accidents/" in lowered:
        return "M6"
    if "/transit/" in lowered:
        return "M7"
    if "/traffic/" in lowered:
        return "M3"
    if "/simulation/" in lowered or "scenario" in lowered:
        return "M9"
    if "/assistant/" in lowered or lowered.startswith("catalog/"):
        return "M10" if "/assistant/" in lowered else "platform"
    for probe in (rel_path, title):
        match = _MODULE_RE.search(probe)
        if match:
            return f"M{match.group(1)}"
    return "platform"


def infer_city_scope(rel_path: str, text_sample: str = "") -> str:
    """Infer primary city scope without conflating benchmark cities with Kolkata."""
    lowered = rel_path.lower()
    if "los_angeles" in lowered or "metr_la" in lowered or "pems_bay" in lowered:
        return "la"
    if "nyc" in lowered or "mta" in lowered:
        return "nyc"
    if "kolkata" in lowered or "flood" in lowered or "accident" in lowered or "air_quality" in lowered:
        return "kolkata"
    sample = text_sample[:1500].lower()
    hits = {
        city
        for city, marker in (("kolkata", "kolkata"), ("nyc", "nyc mta"), ("la", "metr-la"))
        if marker in sample
    }
    if len(hits) == 1:
        return next(iter(hits))
    return "platform"


def infer_doc_type(rel_path: str, source_type: SourceType) -> DocType:
    """Classify document type for downstream metadata-filtered retrieval."""
    if source_type == SourceType.CITY_CONFIG:
        return DocType.CITY_CONFIG
    if source_type == SourceType.CAPABILITY_CATALOG:
        return DocType.CAPABILITY_CATALOG
    if source_type == SourceType.MODEL_METADATA:
        return DocType.MODEL_REGISTRY
    if source_type == SourceType.EVALUATION_REPORT:
        return DocType.EVALUATION_REPORT
    name = Path(rel_path).name.lower()
    if name == "readme.md":
        return DocType.README
    if "api_reference" in name or name == "api.md":
        return DocType.API_REFERENCE
    if "audit" in name:
        return DocType.AUDIT
    if "specification" in name or "spec" in name:
        return DocType.SPECIFICATION
    if "architecture" in name:
        return DocType.ARCHITECTURE
    if "roadmap" in name:
        return DocType.ROADMAP
    if "modules" in name:
        return DocType.MODULE_DOC
    if "report" in name or "checkpoint" in name or "summary" in name:
        return DocType.REPORT
    return DocType.GUIDE


def extract_version(content_sha256: str, text: str) -> str:
    """Extract explicit version string if present, else return short content digest."""
    match = _VERSION_RE.search(text[:2000])
    if match:
        return match.group(1)
    return f"sha256:{content_sha256[:12]}"


def _split_blocks_preserving_fences(text: str) -> list[str]:
    """Split Markdown section body into paragraph/fenced-code blocks without breaking fences."""
    blocks: list[str] = []
    current: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0

    for line in text.split("\n"):
        fence_match = _FENCE_RE.match(line)
        if fence_match:
            token = fence_match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = token[0]
                fence_len = len(token)
            elif token[0] == fence_char and len(token) >= fence_len:
                in_fence = False
                current.append(line)
                blocks.append("\n".join(current).strip())
                current = []
                continue
        if not in_fence and not line.strip():
            if current:
                blocks.append("\n".join(current).strip())
                current = []
        else:
            current.append(line)

    if current:
        blocks.append("\n".join(current).strip())
    return [b for b in blocks if b]


def _hard_split_oversized_prose(block: str, max_chars: int) -> list[str]:
    """Deterministically split oversized non-fenced prose blocks to stay <= max_chars."""
    if len(block) <= max_chars or block.lstrip().startswith(("```", "~~~")):
        return [block]
    parts: list[str] = []
    lines = block.split("\n")
    buf: list[str] = []
    buf_len = 0
    for line in lines:
        add_len = len(line) + (1 if buf else 0)
        if buf and buf_len + add_len > max_chars:
            parts.append("\n".join(buf).strip())
            buf = []
            buf_len = 0
        if len(line) > max_chars:
            start = 0
            while start < len(line):
                end = min(start + max_chars, len(line))
                if end < len(line):
                    space_idx = line.rfind(" ", start, end)
                    if space_idx > start + max_chars // 2:
                        end = space_idx
                piece = line[start:end].strip()
                if piece:
                    parts.append(piece)
                start = end
                while start < len(line) and line[start] == " ":
                    start += 1
        else:
            buf.append(line)
            buf_len += add_len
    if buf:
        parts.append("\n".join(buf).strip())
    return [p for p in parts if p]


def chunk_markdown(
    text: str,
    title: str,
    *,
    target_chars: int = 700,
    max_chars: int = 1200,
) -> list[tuple[str, str]]:
    """Split normalized Markdown into (heading_breadcrumb, chunk_text) pairs."""
    sections: list[tuple[str, list[str]]] = []
    heading_stack: dict[int, str] = {}
    current_breadcrumb = title
    current_lines: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0

    for line in text.split("\n"):
        fence_match = _FENCE_RE.match(line)
        if fence_match:
            token = fence_match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = token[0]
                fence_len = len(token)
            elif token[0] == fence_char and len(token) >= fence_len:
                in_fence = False
            current_lines.append(line)
            continue

        if not in_fence:
            heading_match = _HEADING_RE.match(line)
            if heading_match:
                if any(s.strip() for s in current_lines):
                    sections.append((current_breadcrumb, current_lines))
                level = len(heading_match.group(1))
                heading_text = heading_match.group(2).strip() or title
                for existing_level in [lvl for lvl in heading_stack if lvl >= level]:
                    del heading_stack[existing_level]
                heading_stack[level] = heading_text
                ordered = [heading_stack[lvl] for lvl in sorted(heading_stack)]
                current_breadcrumb = " > ".join(ordered)
                current_lines = [line]
                continue
        current_lines.append(line)

    if any(s.strip() for s in current_lines):
        sections.append((current_breadcrumb, current_lines))

    chunks: list[tuple[str, str]] = []
    for breadcrumb, lines in sections:
        body = "\n".join(lines).strip()
        if not body:
            continue
        raw_blocks = _split_blocks_preserving_fences(body)
        expanded: list[str] = []
        for blk in raw_blocks:
            expanded.extend(_hard_split_oversized_prose(blk, max_chars=max_chars))

        buf: list[str] = []
        buf_len = 0
        for blk in expanded:
            sep = 2 if buf else 0
            if buf and buf_len + sep + len(blk) > max_chars:
                chunks.append((breadcrumb, "\n\n".join(buf).strip()))
                buf = [blk]
                buf_len = len(blk)
            elif buf and buf_len >= target_chars:
                chunks.append((breadcrumb, "\n\n".join(buf).strip()))
                buf = [blk]
                buf_len = len(blk)
            else:
                buf.append(blk)
                buf_len += sep + len(blk)
        if buf:
            chunks.append((breadcrumb, "\n\n".join(buf).strip()))
    return [(bc, txt) for bc, txt in chunks if txt]


def extract_city_config_markdown(raw_text: str, rel_path: str) -> tuple[str, str]:
    """Parse city YAML configuration safely and render deterministic Markdown summary."""
    parsed = yaml.safe_load(raw_text)
    if not isinstance(parsed, dict) or not parsed:
        raise ValueError("City config YAML must parse to a non-empty mapping.")
    city_name = str(parsed.get("display_name") or parsed.get("city_id") or Path(rel_path).stem)
    title = f"City Configuration: {city_name}"
    lines = [
        f"# {title}",
        "",
        f"- **city_id**: `{parsed.get('city_id', 'unknown')}`",
        f"- **country**: {parsed.get('country', 'unknown')}",
        f"- **city_role**: `{parsed.get('city_role', 'unknown')}`",
        f"- **timezone**: `{parsed.get('timezone', 'unknown')}`",
        f"- **storage_crs**: `{parsed.get('storage_crs', 'unknown')}`",
        f"- **metric_crs**: `{parsed.get('metric_crs', 'unknown')}`",
    ]
    bounds = parsed.get("bounds")
    if isinstance(bounds, dict):
        lines.extend(
            [
                "",
                "## Spatial Bounds",
                f"- Latitude: `{bounds.get('min_lat')}` to `{bounds.get('max_lat')}`",
                f"- Longitude: `{bounds.get('min_lon')}` to `{bounds.get('max_lon')}`",
            ]
        )
    admin = parsed.get("admin_boundary")
    if isinstance(admin, dict):
        lines.extend(
            [
                "",
                "## Administrative Boundary",
                f"- Authority: {admin.get('authority')}",
                f"- Unit type: {admin.get('unit_type')}",
                f"- Known unit count: {admin.get('known_unit_count')}",
                f"- Source reference: {admin.get('source_reference')}",
            ]
        )
    refs = parsed.get("reference_points")
    if isinstance(refs, list) and refs:
        lines.extend(["", "## Reference Points"])
        for pt in refs[:25]:
            if isinstance(pt, dict):
                lines.append(
                    f"- {pt.get('name')} ({pt.get('role', 'point')}): "
                    f"`{pt.get('latitude')}, {pt.get('longitude')}`"
                )
    return title, normalize_text("\n".join(lines))


def _summarize_json_value(value: Any, *, max_list_items: int, depth: int = 0) -> list[str]:
    indent = "  " * min(depth, 4)
    if depth >= 4:
        if isinstance(value, dict):
            return [f"{indent}- *(mapping with {len(value)} keys)*"]
        if isinstance(value, list):
            return [f"{indent}- *(list with {len(value)} items)*"]
        return [f"{indent}- `{value}`"]
    if isinstance(value, dict):
        out: list[str] = []
        for key in sorted(value.keys(), key=str):
            sub = value[key]
            if isinstance(sub, (dict, list)):
                out.append(f"{indent}- **{key}**:")
                out.extend(_summarize_json_value(sub, max_list_items=max_list_items, depth=depth + 1))
            else:
                out.append(f"{indent}- **{key}**: `{sub}`")
        return out
    if isinstance(value, list):
        out = []
        shown = value[:max_list_items]
        for idx, item in enumerate(shown):
            if isinstance(item, (dict, list)):
                out.append(f"{indent}- **[{idx}]**:")
                out.extend(_summarize_json_value(item, max_list_items=max_list_items, depth=depth + 1))
            else:
                out.append(f"{indent}- `{item}`")
        if len(value) > max_list_items:
            out.append(f"{indent}- *({len(value) - max_list_items} additional items truncated)*")
        return out
    return [f"{indent}- `{value}`"]


def extract_json_metadata_markdown(
    raw_text: str,
    rel_path: str,
    *,
    max_list_items: int = 25,
) -> tuple[str, str]:
    """Parse JSON metadata/report safely into compact, bounded Markdown."""
    parsed = json.loads(raw_text)
    if not isinstance(parsed, dict) or not parsed:
        raise ValueError("Metadata JSON must parse to a non-empty object.")
    stem = Path(rel_path).stem.replace("_", " ").title()
    title = f"Artifact Metadata: {stem}"
    lines = [f"# {title}", "", f"**Source:** `{rel_path}`", ""]
    lines.extend(_summarize_json_value(parsed, max_list_items=max_list_items, depth=0))
    return title, normalize_text("\n".join(lines))


def _discover_candidates(repo_root: Path, config: KnowledgePrepConfig) -> list[_Candidate]:
    candidates: list[_Candidate] = []
    excluded = {p.replace("\\", "/") for p in config.exclude_paths}

    # 1. Fresh-clone built-in platform catalog
    for entry in build_builtin_catalog_entries():
        if entry.source_path not in excluded:
            candidates.append(
                _Candidate(
                    source_path=entry.source_path,
                    source_type=entry.source_type,
                    fresh_clone_reproducible=True,
                    builtin_content=entry.content,
                    builtin_title=entry.title,
                    builtin_module=entry.module,
                    builtin_city_scope=entry.city_scope,
                    builtin_doc_type=entry.doc_type,
                )
            )

    # 2. README.md
    readme = repo_root / "README.md"
    if readme.is_file() and "README.md" not in excluded:
        candidates.append(
            _Candidate(
                source_path="README.md",
                source_type=SourceType.MARKDOWN_DOC,
                fresh_clone_reproducible=True,
                file_path=readme,
            )
        )

    # 3. docs/*.md
    docs_dir = repo_root / "docs"
    if docs_dir.is_dir():
        for path in sorted(docs_dir.glob("*.md")):
            if path.is_file():
                rel = path.relative_to(repo_root).as_posix()
                if rel not in excluded:
                    candidates.append(
                        _Candidate(
                            source_path=rel,
                            source_type=SourceType.MARKDOWN_DOC,
                            fresh_clone_reproducible=True,
                            file_path=path,
                        )
                    )

    # 4. configs/cities/*.yaml
    cities_dir = repo_root / "configs" / "cities"
    if cities_dir.is_dir():
        for path in sorted(cities_dir.glob("*.yaml")):
            if path.is_file():
                rel = path.relative_to(repo_root).as_posix()
                if rel not in excluded:
                    candidates.append(
                        _Candidate(
                            source_path=rel,
                            source_type=SourceType.CITY_CONFIG,
                            fresh_clone_reproducible=True,
                            file_path=path,
                        )
                    )

    # 5. Optional local metadata / evaluation JSON artifacts (gitignored)
    if config.include_local_artifacts:
        models_dir = repo_root / "artifacts" / "models"
        if models_dir.is_dir():
            for path in sorted(models_dir.rglob("*.json")):
                if not path.is_file():
                    continue
                name = path.name.lower()
                if (
                    name == "model_registry.json"
                    or "evaluation" in name
                    or "experiment_metadata" in name
                    or name.endswith("_config.json")
                    or name.endswith("_summary.json")
                ):
                    rel = path.relative_to(repo_root).as_posix()
                    if rel not in excluded:
                        stype = (
                            SourceType.EVALUATION_REPORT
                            if "evaluation" in name or "summary" in name
                            else SourceType.MODEL_METADATA
                        )
                        candidates.append(
                            _Candidate(
                                source_path=rel,
                                source_type=stype,
                                fresh_clone_reproducible=False,
                                file_path=path,
                            )
                        )

        reports_dir = repo_root / "artifacts" / "reports"
        if reports_dir.is_dir():
            for path in sorted(reports_dir.rglob("*.json")):
                if not path.is_file():
                    continue
                rel = path.relative_to(repo_root).as_posix()
                # Avoid self-ingesting M10.3's own generated run report.
                if rel.startswith("artifacts/reports/assistant/"):
                    continue
                if rel not in excluded:
                    candidates.append(
                        _Candidate(
                            source_path=rel,
                            source_type=SourceType.EVALUATION_REPORT,
                            fresh_clone_reproducible=False,
                            file_path=path,
                        )
                    )

    candidates.sort(key=lambda c: c.source_path)
    return candidates


def _make_doc_id(source_path: str) -> str:
    return f"doc_{sha256_text(source_path)[:16]}"


def _load_previous_state(
    output_dir: Path,
    chunker_version: str,
) -> tuple[dict[str, KnowledgeDocument], dict[str, list[KnowledgeChunk]]]:
    manifest_path = output_dir / _MANIFEST_FILENAME
    chunks_path = output_dir / _CHUNKS_FILENAME
    if not (manifest_path.is_file() and chunks_path.is_file()):
        return {}, {}
    try:
        prev_manifest = KnowledgeManifest.model_validate_json(
            manifest_path.read_text(encoding="utf-8")
        )
        if prev_manifest.chunker_version != chunker_version:
            return {}, {}
        prev_docs = {doc.source_path: doc for doc in prev_manifest.documents}
        df = pd.read_parquet(chunks_path)
        chunks_by_doc: dict[str, list[KnowledgeChunk]] = {}
        for record in df.to_dict(orient="records"):
            chunk = KnowledgeChunk.model_validate(record)
            chunks_by_doc.setdefault(chunk.source_path, []).append(chunk)
        for chunk_list in chunks_by_doc.values():
            chunk_list.sort(key=lambda c: c.chunk_index)
        return prev_docs, chunks_by_doc
    except Exception:
        return {}, {}


def _build_chunks(
    *,
    doc_id: str,
    source_path: str,
    source_type: SourceType,
    title: str,
    module: str,
    city_scope: str,
    doc_type: DocType,
    version: str,
    content_sha256: str,
    fresh_clone_reproducible: bool,
    normalized_text: str,
    config: KnowledgePrepConfig,
) -> list[KnowledgeChunk]:
    pairs = chunk_markdown(
        normalized_text,
        title,
        target_chars=config.target_chunk_chars,
        max_chars=config.max_chunk_chars,
    )
    chunks: list[KnowledgeChunk] = []
    for idx, (breadcrumb, chunk_text) in enumerate(pairs):
        chunk_sha = sha256_text(f"{breadcrumb}\n{chunk_text}")
        chunks.append(
            KnowledgeChunk(
                chunk_id=f"{source_path}::c{idx:03d}",
                doc_id=doc_id,
                source_path=source_path,
                source_type=source_type,
                title=title,
                heading_breadcrumb=breadcrumb,
                chunk_index=idx,
                char_count=len(chunk_text),
                word_count=len(chunk_text.split()),
                module=module,
                city_scope=city_scope,
                doc_type=doc_type,
                version=version,
                content_sha256=content_sha256,
                chunk_sha256=chunk_sha,
                fresh_clone_reproducible=fresh_clone_reproducible,
                text=chunk_text,
            )
        )
    return chunks


def _compute_corpus_sha256(chunks: list[KnowledgeChunk]) -> str:
    ordered = sorted(chunks, key=lambda c: c.chunk_id)
    payload = "\n".join(f"{c.chunk_id}:{c.chunk_sha256}" for c in ordered)
    return sha256_text(payload)


def _persist_store(
    output_dir: Path,
    manifest: KnowledgeManifest,
    chunks: list[KnowledgeChunk],
) -> tuple[Path, Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    docs_path = output_dir / _DOCUMENTS_FILENAME
    chunks_path = output_dir / _CHUNKS_FILENAME
    manifest_path = output_dir / _MANIFEST_FILENAME

    doc_rows = [
        doc.model_dump(mode="json")
        for doc in sorted(manifest.documents, key=lambda d: d.source_path)
    ]
    doc_cols = list(KnowledgeDocument.model_fields.keys())
    pd.DataFrame(doc_rows, columns=doc_cols).to_parquet(docs_path, index=False)

    chunk_rows = [
        chk.model_dump(mode="json")
        for chk in sorted(chunks, key=lambda c: (c.source_path, c.chunk_index))
    ]
    chunk_cols = list(KnowledgeChunk.model_fields.keys())
    pd.DataFrame(chunk_rows, columns=chunk_cols).to_parquet(chunks_path, index=False)

    manifest_path.write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=False),
        encoding="utf-8",
    )
    return docs_path, chunks_path, manifest_path


def load_knowledge_store(output_dir: Path | None = None) -> tuple[KnowledgeManifest, list[KnowledgeChunk]]:
    """Load persisted M10.3 knowledge manifest and chunks for downstream retrieval."""
    resolved_dir = output_dir or (get_repo_root() / DEFAULT_KNOWLEDGE_OUTPUT_DIR)
    manifest_path = resolved_dir / _MANIFEST_FILENAME
    chunks_path = resolved_dir / _CHUNKS_FILENAME
    if not manifest_path.is_file() or not chunks_path.is_file():
        raise FileNotFoundError(
            "Knowledge store artifacts not found. Run scripts/run_m10_3_knowledge_prep.py first."
        )
    manifest = KnowledgeManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    df = pd.read_parquet(chunks_path)
    chunks = [KnowledgeChunk.model_validate(row) for row in df.to_dict(orient="records")]
    chunks.sort(key=lambda c: (c.source_path, c.chunk_index))
    return manifest, chunks


def _rel_display_path(path: Path, repo_root: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return path.name


def run_knowledge_preparation(
    *,
    repo_root: Path | None = None,
    output_dir: Path | None = None,
    report_path: Path | None = None,
    config: KnowledgePrepConfig | None = None,
) -> KnowledgePrepReport:
    """Execute the controlled, deterministic, incremental M10.3 knowledge pipeline."""
    root = (repo_root or get_repo_root()).resolve()
    cfg = config or KnowledgePrepConfig()
    out_dir = (output_dir or (root / DEFAULT_KNOWLEDGE_OUTPUT_DIR)).resolve()

    prev_docs: dict[str, KnowledgeDocument] = {}
    prev_chunks: dict[str, list[KnowledgeChunk]] = {}
    if cfg.incremental:
        prev_docs, prev_chunks = _load_previous_state(out_dir, cfg.chunker_version)

    candidates = _discover_candidates(root, cfg)
    documents: list[KnowledgeDocument] = []
    all_chunks: list[KnowledgeChunk] = []
    seen_content_owner: dict[str, str] = {}
    current_paths: set[str] = set()
    secret_rejections = 0

    for cand in candidates:
        rel_path = cand.source_path
        current_paths.add(rel_path)
        doc_id = _make_doc_id(rel_path)
        prev = prev_docs.get(rel_path)

        # Boundary check (skip denylisted or escaping paths)
        deny_reason = is_denylisted_path(rel_path)
        if deny_reason is not None:
            documents.append(
                KnowledgeDocument(
                    doc_id=doc_id,
                    source_path=rel_path,
                    source_type=cand.source_type,
                    title=Path(rel_path).stem,
                    module=infer_module(rel_path),
                    city_scope=infer_city_scope(rel_path),
                    doc_type=infer_doc_type(rel_path, cand.source_type),
                    version="skipped",
                    content_sha256="",
                    fresh_clone_reproducible=cand.fresh_clone_reproducible,
                    status=IngestionStatus.DENYLISTED_SKIPPED,
                    skip_reason=deny_reason,
                )
            )
            continue

        if cand.file_path is not None and not _is_within_root(cand.file_path, root):
            documents.append(
                KnowledgeDocument(
                    doc_id=doc_id,
                    source_path=rel_path,
                    source_type=cand.source_type,
                    title=Path(rel_path).stem,
                    module=infer_module(rel_path),
                    city_scope=infer_city_scope(rel_path),
                    doc_type=infer_doc_type(rel_path, cand.source_type),
                    version="skipped",
                    content_sha256="",
                    fresh_clone_reproducible=cand.fresh_clone_reproducible,
                    status=IngestionStatus.DENYLISTED_SKIPPED,
                    skip_reason="escapes_repo_root",
                )
            )
            continue

        # Extract & read raw content safely
        try:
            if cand.builtin_content is not None:
                raw_text = cand.builtin_content
            else:
                assert cand.file_path is not None
                if cand.source_type in {SourceType.MODEL_METADATA, SourceType.EVALUATION_REPORT}:
                    if cand.file_path.stat().st_size > cfg.max_json_bytes:
                        documents.append(
                            KnowledgeDocument(
                                doc_id=doc_id,
                                source_path=rel_path,
                                source_type=cand.source_type,
                                title=Path(rel_path).stem,
                                module=infer_module(rel_path),
                                city_scope=infer_city_scope(rel_path),
                                doc_type=infer_doc_type(rel_path, cand.source_type),
                                version="skipped",
                                content_sha256="",
                                fresh_clone_reproducible=cand.fresh_clone_reproducible,
                                status=IngestionStatus.MALFORMED_SKIPPED,
                                skip_reason="json_exceeds_max_bytes",
                            )
                        )
                        continue
                raw_text = cand.file_path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError) as exc:
            documents.append(
                KnowledgeDocument(
                    doc_id=doc_id,
                    source_path=rel_path,
                    source_type=cand.source_type,
                    title=Path(rel_path).stem,
                    module=infer_module(rel_path),
                    city_scope=infer_city_scope(rel_path),
                    doc_type=infer_doc_type(rel_path, cand.source_type),
                    version="skipped",
                    content_sha256="",
                    fresh_clone_reproducible=cand.fresh_clone_reproducible,
                    status=IngestionStatus.MALFORMED_SKIPPED,
                    skip_reason=f"read_error:{type(exc).__name__}",
                )
            )
            continue

        # Empty check before parsing
        if not normalize_text(raw_text):
            documents.append(
                KnowledgeDocument(
                    doc_id=doc_id,
                    source_path=rel_path,
                    source_type=cand.source_type,
                    title=Path(rel_path).stem,
                    module=infer_module(rel_path),
                    city_scope=infer_city_scope(rel_path),
                    doc_type=infer_doc_type(rel_path, cand.source_type),
                    version="empty",
                    content_sha256=sha256_text(""),
                    fresh_clone_reproducible=cand.fresh_clone_reproducible,
                    status=IngestionStatus.EMPTY_SKIPPED,
                    skip_reason="empty_content",
                )
            )
            continue

        # Secret scan on raw text before chunking or indexing
        secret_rule = detect_secret_pattern(raw_text)
        if secret_rule is not None:
            secret_rejections += 1
            documents.append(
                KnowledgeDocument(
                    doc_id=doc_id,
                    source_path=rel_path,
                    source_type=cand.source_type,
                    title=Path(rel_path).stem,
                    module=infer_module(rel_path),
                    city_scope=infer_city_scope(rel_path),
                    doc_type=infer_doc_type(rel_path, cand.source_type),
                    version="rejected",
                    content_sha256="",
                    fresh_clone_reproducible=cand.fresh_clone_reproducible,
                    status=IngestionStatus.SECRET_REJECTED,
                    skip_reason=secret_rule,
                )
            )
            continue

        # Format-specific deterministic extraction
        try:
            if cand.source_type == SourceType.CITY_CONFIG:
                title, normalized_text = extract_city_config_markdown(raw_text, rel_path)
            elif cand.source_type in {SourceType.MODEL_METADATA, SourceType.EVALUATION_REPORT}:
                title, normalized_text = extract_json_metadata_markdown(
                    raw_text,
                    rel_path,
                    max_list_items=cfg.max_json_list_items,
                )
            else:
                normalized_text = normalize_text(raw_text)
                title = cand.builtin_title or _extract_markdown_title(
                    normalized_text, Path(rel_path).stem.replace("_", " ")
                )
        except Exception as exc:
            documents.append(
                KnowledgeDocument(
                    doc_id=doc_id,
                    source_path=rel_path,
                    source_type=cand.source_type,
                    title=Path(rel_path).stem,
                    module=infer_module(rel_path),
                    city_scope=infer_city_scope(rel_path),
                    doc_type=infer_doc_type(rel_path, cand.source_type),
                    version="malformed",
                    content_sha256="",
                    fresh_clone_reproducible=cand.fresh_clone_reproducible,
                    status=IngestionStatus.MALFORMED_SKIPPED,
                    skip_reason=f"parse_error:{type(exc).__name__}",
                )
            )
            continue

        if not normalized_text:
            documents.append(
                KnowledgeDocument(
                    doc_id=doc_id,
                    source_path=rel_path,
                    source_type=cand.source_type,
                    title=title,
                    module=infer_module(rel_path, title),
                    city_scope=infer_city_scope(rel_path),
                    doc_type=infer_doc_type(rel_path, cand.source_type),
                    version="empty",
                    content_sha256=sha256_text(""),
                    fresh_clone_reproducible=cand.fresh_clone_reproducible,
                    status=IngestionStatus.EMPTY_SKIPPED,
                    skip_reason="empty_after_normalization",
                )
            )
            continue

        content_sha = sha256_text(normalized_text)
        module = cand.builtin_module or infer_module(rel_path, title)
        city_scope = cand.builtin_city_scope or infer_city_scope(rel_path, normalized_text)
        doc_type = cand.builtin_doc_type or infer_doc_type(rel_path, cand.source_type)
        version = extract_version(content_sha, normalized_text)

        # Exact normalized-content deduplication across distinct source paths
        owner = seen_content_owner.get(content_sha)
        if owner is not None:
            documents.append(
                KnowledgeDocument(
                    doc_id=doc_id,
                    source_path=rel_path,
                    source_type=cand.source_type,
                    title=title,
                    module=module,
                    city_scope=city_scope,
                    doc_type=doc_type,
                    version=version,
                    content_sha256=content_sha,
                    normalized_chars=len(normalized_text),
                    chunk_count=0,
                    fresh_clone_reproducible=cand.fresh_clone_reproducible,
                    status=IngestionStatus.DUPLICATE_SKIPPED,
                    duplicate_of=owner,
                    skip_reason="exact_content_duplicate",
                )
            )
            continue
        seen_content_owner[content_sha] = rel_path

        # Incremental reuse when content hash matches previously indexed document
        if (
            cfg.incremental
            and prev is not None
            and prev.content_sha256 == content_sha
            and prev.status in {IngestionStatus.INDEXED, IngestionStatus.UNCHANGED, IngestionStatus.UPDATED}
            and rel_path in prev_chunks
        ):
            reused = prev_chunks[rel_path]
            all_chunks.extend(reused)
            documents.append(
                KnowledgeDocument(
                    doc_id=doc_id,
                    source_path=rel_path,
                    source_type=cand.source_type,
                    title=title,
                    module=module,
                    city_scope=city_scope,
                    doc_type=doc_type,
                    version=version,
                    revision=prev.revision,
                    content_sha256=content_sha,
                    normalized_chars=len(normalized_text),
                    chunk_count=len(reused),
                    fresh_clone_reproducible=cand.fresh_clone_reproducible,
                    status=IngestionStatus.UNCHANGED,
                )
            )
            continue

        # New or updated document -> deterministic section-aware chunking
        doc_chunks = _build_chunks(
            doc_id=doc_id,
            source_path=rel_path,
            source_type=cand.source_type,
            title=title,
            module=module,
            city_scope=city_scope,
            doc_type=doc_type,
            version=version,
            content_sha256=content_sha,
            fresh_clone_reproducible=cand.fresh_clone_reproducible,
            normalized_text=normalized_text,
            config=cfg,
        )
        all_chunks.extend(doc_chunks)
        is_update = (
            prev is not None
            and prev.status in {IngestionStatus.INDEXED, IngestionStatus.UNCHANGED, IngestionStatus.UPDATED}
        )
        revision = (prev.revision + 1) if is_update and prev is not None else 1
        status = IngestionStatus.UPDATED if is_update else IngestionStatus.INDEXED

        documents.append(
            KnowledgeDocument(
                doc_id=doc_id,
                source_path=rel_path,
                source_type=cand.source_type,
                title=title,
                module=module,
                city_scope=city_scope,
                doc_type=doc_type,
                version=version,
                revision=revision,
                content_sha256=content_sha,
                normalized_chars=len(normalized_text),
                chunk_count=len(doc_chunks),
                fresh_clone_reproducible=cand.fresh_clone_reproducible,
                status=status,
            )
        )

    # Record previously indexed documents that vanished from disk
    if cfg.incremental and prev_docs:
        for old_path, old_doc in sorted(prev_docs.items()):
            if old_path not in current_paths and old_doc.status != IngestionStatus.REMOVED:
                documents.append(
                    old_doc.model_copy(
                        update={
                            "chunk_count": 0,
                            "status": IngestionStatus.REMOVED,
                            "skip_reason": "source_deleted",
                        }
                    )
                )

    documents.sort(key=lambda d: d.source_path)
    all_chunks.sort(key=lambda c: (c.source_path, c.chunk_index))

    status_counts = dict(sorted(Counter(d.status.value for d in documents).items()))
    active_statuses = {
        IngestionStatus.INDEXED,
        IngestionStatus.UNCHANGED,
        IngestionStatus.UPDATED,
    }
    indexed_docs = [d for d in documents if d.status in active_statuses]
    source_type_counts = dict(sorted(Counter(d.source_type.value for d in indexed_docs).items()))
    corpus_sha = _compute_corpus_sha256(all_chunks)
    generated_at = datetime.now(UTC).isoformat()

    manifest = KnowledgeManifest(
        chunker_version=cfg.chunker_version,
        generated_at_utc=generated_at,
        fresh_clone_only=not cfg.include_local_artifacts,
        incremental=cfg.incremental,
        corpus_sha256=corpus_sha,
        total_candidates=len(candidates),
        indexed_documents=len(indexed_docs),
        total_chunks=len(all_chunks),
        status_counts=status_counts,
        source_type_counts=source_type_counts,
        documents=documents,
    )

    docs_path, chunks_path, manifest_path = _persist_store(out_dir, manifest, all_chunks)

    repo_relative_only = all(
        is_denylisted_path(d.source_path) is None for d in indexed_docs
    ) and all(not c.source_path.startswith("/") and ":/" not in c.source_path for c in all_chunks)

    report = KnowledgePrepReport(
        chunker_version=cfg.chunker_version,
        generated_at_utc=generated_at,
        fresh_clone_only=not cfg.include_local_artifacts,
        incremental=cfg.incremental,
        corpus_sha256=corpus_sha,
        total_candidates=len(candidates),
        indexed_documents=len(indexed_docs),
        total_chunks=len(all_chunks),
        status_counts=status_counts,
        source_type_counts=source_type_counts,
        output_dir=_rel_display_path(out_dir, root),
        documents_file=_rel_display_path(docs_path, root),
        chunks_file=_rel_display_path(chunks_path, root),
        manifest_file=_rel_display_path(manifest_path, root),
        invariants={
            "no_secrets_ingested": True,
            "no_raw_datasets_ingested": True,
            "repo_relative_paths_only": repo_relative_only,
        },
        limitations=[
            "Bulk Parquet/DuckDB datasets are intentionally excluded; query them via analytical tools.",
            "Local JSON metadata under artifacts/ is gitignored and absent on a fresh clone (--fresh-clone-only reproduces core knowledge).",
            "Lexical normalization and chunking only; retrieval index (TF-IDF) and query engine belong to subsequent M10 stages.",
        ],
    )

    if report_path is not None:
        resolved_report = report_path.resolve()
        resolved_report.parent.mkdir(parents=True, exist_ok=True)
        resolved_report.write_text(
            json.dumps(report.model_dump(mode="json"), indent=2),
            encoding="utf-8",
        )
    return report
