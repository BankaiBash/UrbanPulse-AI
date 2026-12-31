"""M11.9 — Production security controls: admin auth, rate limiting, and verified model loading."""

from __future__ import annotations

import hashlib
import hmac
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import joblib
from fastapi import HTTPException, Request

from app.core.settings import AppSettings, get_settings


def require_admin_access(request: Request) -> None:
    """Protect mutating operational endpoints (pipeline run/upload).

    Behavior:
    - If URBANPULSE_ADMIN_API_KEY is configured (any environment), require matching
      `X-Admin-API-Key` header via constant-time comparison.
    - In `production` with no URBANPULSE_ADMIN_API_KEY configured, fail closed (403).
    - In `development`/`test` with no key configured, preserve existing local workflow.
    """
    settings: AppSettings = get_settings()
    configured_key = (
        settings.admin_api_key.get_secret_value().strip()
        if settings.admin_api_key is not None
        else ""
    )
    if not configured_key:
        if settings.is_production:
            raise HTTPException(
                status_code=403,
                detail="Protected operational endpoints are disabled in production unless URBANPULSE_ADMIN_API_KEY is configured.",
            )
        return

    provided = request.headers.get("X-Admin-API-Key", "").strip()
    if not provided or not hmac.compare_digest(provided, configured_key):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid X-Admin-API-Key header.",
        )


class SlidingWindowRateLimiter:
    """Thread-safe per-client-IP sliding-window rate limiter (60s window)."""

    def __init__(self, max_requests_per_minute: int = 180) -> None:
        self.max_requests = max(1, int(max_requests_per_minute))
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, client_key: str, *, now: float | None = None) -> tuple[bool, int]:
        ts = time.monotonic() if now is None else now
        cutoff = ts - 60.0
        with self._lock:
            q = self._buckets.setdefault(client_key, deque())
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                retry_after = max(1, int(60.0 - (ts - q[0])))
                return False, retry_after
            q.append(ts)
            # Evict stale idle keys if map grows large
            if len(self._buckets) > 4096:
                stale = [k for k, v in self._buckets.items() if not v or v[-1] <= cutoff]
                for k in stale:
                    del self._buckets[k]
            return True, 0


def safe_load_verified_joblib(
    artifact_path: Path,
    *,
    expected_sha256: str,
    allowed_root: Path,
) -> Any:
    """Load a joblib model ONLY after path-containment and SHA-256 verification.

    Prevents path traversal and mitigates tampered pickle/joblib deserialization.
    """
    resolved_root = allowed_root.resolve()
    resolved_target = artifact_path.resolve()
    try:
        resolved_target.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError("Model artifact path escapes allowed root directory.") from exc

    if not resolved_target.is_file():
        raise FileNotFoundError(f"Model artifact not found: {resolved_target.name}")

    h = hashlib.sha256()
    with resolved_target.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    actual = h.hexdigest()
    if not hmac.compare_digest(actual.lower(), expected_sha256.strip().lower()):
        raise ValueError("Model artifact SHA-256 integrity mismatch; refusing to deserialize.")

    return joblib.load(resolved_target)
