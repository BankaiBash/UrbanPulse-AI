"""M11.7 — Portable repository hygiene, secret-scan, and workflow-YAML check (local & GitHub Actions)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

_FORBIDDEN_TRACKED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:^|/)\.env(?:\.local|\.prod|\.dev)?$"),
    re.compile(r"\.(?:duckdb|parquet|geoparquet|joblib|pkl|onnx|tif|tiff|pbf)$", re.IGNORECASE),
    re.compile(r"(?:^|/)node_modules/"),
    re.compile(r"(?:^|/)\.venv/"),
    re.compile(r"^artifacts/(?:experiments|registry|pipelines|monitoring|drift)/"),
    re.compile(r"^data/(?:raw|processed|curated|cache|warehouses)/(?!\.gitkeep$)"),
    re.compile(r"^artifacts/(?:models|reports|mlruns)/(?!\.gitkeep$)"),
)

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pem_private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("openai_anthropic_key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
)

_PERSONAL_PATH_RE = re.compile(
    r"(?i)(?:C:\\Users\\(?!<user>|<username>)[^\s\"'<>|]+|file:///C:/Users/(?!<user>|<username>))"
)

_TEXT_EXTENSIONS = {".py", ".ts", ".tsx", ".js", ".jsx", ".md", ".yml", ".yaml", ".toml", ".json", ".txt", ".example"}


def _git_ls_files() -> list[str]:
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def run_hygiene_check() -> dict[str, object]:
    tracked = _git_ls_files()
    forbidden_tracked: list[str] = []
    for rel in tracked:
        norm = rel.replace("\\", "/")
        if any(pat.search(norm) for pat in _FORBIDDEN_TRACKED_PATTERNS):
            forbidden_tracked.append(norm)

    secret_hits: list[dict[str, str]] = []
    personal_path_hits: list[dict[str, str]] = []
    for rel in tracked:
        p = ROOT / rel
        if not p.is_file() or p.suffix.lower() not in _TEXT_EXTENSIONS:
            continue
        # Skip test files that intentionally contain synthetic dummy secret/path test vectors
        if rel.replace("\\", "/").startswith("tests/"):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for rule_name, pat in _SECRET_PATTERNS:
            if pat.search(text):
                secret_hits.append({"file": rel, "rule": rule_name})
        # Allow regex definitions inside security/tracker/hygiene modules
        if rel.replace("\\", "/") not in {
            "src/urbanpulse/assistant/security.py",
            "src/urbanpulse/mlops/tracker.py",
            "scripts/ci_hygiene_check.py",
        }:
            if _PERSONAL_PATH_RE.search(text):
                personal_path_hits.append({"file": rel})

    workflow_errors: list[str] = []
    workflow_files = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
    for wf in workflow_files:
        try:
            parsed = yaml.safe_load(wf.read_text(encoding="utf-8"))
            if not isinstance(parsed, dict) or "jobs" not in parsed:
                workflow_errors.append(f"{wf.name}: missing top-level 'jobs' mapping")
        except Exception as exc:
            workflow_errors.append(f"{wf.name}: {exc}")

    passed = not (forbidden_tracked or secret_hits or personal_path_hits or workflow_errors)
    return {
        "passed": passed,
        "tracked_files_checked": len(tracked),
        "workflows_validated": [w.name for w in workflow_files],
        "forbidden_tracked": forbidden_tracked,
        "secret_hits": secret_hits,
        "personal_path_hits": personal_path_hits,
        "workflow_errors": workflow_errors,
    }


def main() -> int:
    result = run_hygiene_check()
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
