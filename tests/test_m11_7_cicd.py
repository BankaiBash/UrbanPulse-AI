"""M11.7 — Validation tests for GitHub Actions CI/CD workflows and hygiene gates."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _load_hygiene_module() -> Any:
    script_path = ROOT / "scripts" / "ci_hygiene_check.py"
    spec = importlib.util.spec_from_file_location("ci_hygiene_check", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_wf(name: str) -> dict[str, Any]:
    path = ROOT / ".github" / "workflows" / name
    assert path.exists(), f"Missing workflow: {path}"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_ci_workflow_structure_security_and_gates() -> None:
    ci = _load_wf("ci.yml")
    # PyYAML parses unquoted `on:` as boolean True in YAML 1.1
    triggers = ci.get("on") or ci.get(True)
    assert isinstance(triggers, dict)
    assert "pull_request" in triggers
    assert "push" in triggers

    assert ci.get("permissions") == {"contents": "read"}
    jobs = ci["jobs"]
    assert {"repo-hygiene", "backend-quality", "frontend-quality"} <= set(jobs.keys())

    raw = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for expected_cmd in (
        "scripts/ci_hygiene_check.py",
        "pip check",
        "ruff check",
        "mypy src backend",
        "pytest",
        "npm ci",
        "npm run typecheck",
        "npm test",
        "npm run build",
    ):
        assert expected_cmd in raw

    # Ensure CI never deploys automatically or uploads private datasets/models
    assert not any("deploy" in job_name.lower() for job_name in jobs)
    for forbidden_action in ("vercel deploy", "fly deploy", "docker push", "upload-artifact"):
        assert forbidden_action not in raw.lower()


def test_release_workflow_separated_and_manual_only() -> None:
    rel = _load_wf("release-validation.yml")
    triggers = rel.get("on") or rel.get(True)
    assert isinstance(triggers, dict)
    assert list(triggers.keys()) == ["workflow_dispatch"]
    assert rel.get("permissions") == {"contents": "read"}


def test_local_hygiene_check_passes() -> None:
    hygiene = _load_hygiene_module()
    result = hygiene.run_hygiene_check()
    assert result["passed"] is True, f"Hygiene failures: {result}"
    assert result["forbidden_tracked"] == []
    assert result["secret_hits"] == []
    assert result["personal_path_hits"] == []
    assert result["workflow_errors"] == []
