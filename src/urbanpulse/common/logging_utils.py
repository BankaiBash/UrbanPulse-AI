"""Structured JSON logging with run_id context and credential redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

_CURRENT_RUN_ID: ContextVar[str | None] = ContextVar("urbanpulse_run_id", default=None)

_SENSITIVE_SUBSTRINGS = ("api_key", "apikey", "secret", "password", "token", "authorization")
_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{10,}"),
    re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{16,}\b"),
)


def set_run_id(run_id: str | None) -> None:
    """Bind a pipeline/request run_id to the current execution context."""
    _CURRENT_RUN_ID.set(run_id)


def get_run_id() -> str | None:
    """Return the active run_id in the current execution context, if any."""
    return _CURRENT_RUN_ID.get()


def redact_secret_text(text: str) -> str:
    """Scrub credential-like token patterns from arbitrary log strings."""
    cleaned = text
    for pat in _SECRET_VALUE_PATTERNS:
        cleaned = pat.sub("***REDACTED***", cleaned)
    return cleaned


def _redact_sensitive(value: Any, key_name: str = "") -> Any:
    """Recursively redact values associated with credential-like key names or secret patterns."""
    lowered = key_name.lower()
    if any(token in lowered for token in _SENSITIVE_SUBSTRINGS):
        return "***REDACTED***"
    if isinstance(value, str):
        return redact_secret_text(value)
    if isinstance(value, dict):
        return {str(k): _redact_sensitive(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_sensitive(item, key_name) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line structured JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "module": record.name,
            "message": redact_secret_text(record.getMessage()),
        }
        run_id = getattr(record, "run_id", None) or get_run_id()
        if run_id:
            payload["run_id"] = run_id

        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            redacted = _redact_sensitive(extra)
            payload.update(redacted)

        if record.exc_info:
            payload["exception"] = redact_secret_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def get_logger(name: str = "urbanpulse", level: int | str = logging.INFO) -> logging.Logger:
    """Return a configured structured logger without duplicate handlers."""
    logger = logging.getLogger(name)
    resolved_level = getattr(logging, level.upper(), logging.INFO) if isinstance(level, str) else level
    logger.setLevel(resolved_level)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.propagate = False
    return logger


def log_event(
    logger: logging.Logger,
    level: int,
    message: str,
    *,
    run_id: str | None = None,
    **fields: Any,
) -> None:
    """Emit a structured JSON log event with automatic sensitive-field redaction."""
    extra: dict[str, Any] = {"extra_fields": fields}
    if run_id is not None:
        extra["run_id"] = run_id
    logger.log(level, message, extra=extra)
