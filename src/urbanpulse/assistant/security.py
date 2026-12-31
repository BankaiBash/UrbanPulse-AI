"""M10.11 — Shared deterministic security primitives for the Urban Intelligence Assistant.

Pure-Python defense-in-depth utilities (zero extra dependencies) for:
- Redacting common API keys, tokens, private keys, and OS user home paths.
- Detecting direct and history-smuggled prompt-injection / role-spoofing payloads.
- Sanitizing untrusted retrieved document text before synthesis or prompting.
- Enforcing explicit response-size bounds.

NOTE: Regex-based detection and redaction are baseline defense-in-depth controls,
NOT a complete barrier against obfuscated, encoded, or novel adversarial inputs.
"""

from __future__ import annotations

import re

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    # PEM private key blocks (multiline)
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----",
        re.MULTILINE,
    ),
    # Provider-style API keys & tokens
    re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    # Authorization header tokens
    re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{12,}"),
    # Explicit secret env-var / credential assignments
    re.compile(
        r"(?i)\b(?:OPENAQ_API_KEY|URBANPULSE_LLM_API_KEY|OPENAI_API_KEY|"
        r"GEMINI_API_KEY|ANTHROPIC_API_KEY|API_KEY|SECRET_KEY|PASSWORD|ACCESS_TOKEN)"
        r"\s*[:=]\s*[^\s,;\"'`]+"
    ),
)

_LOCAL_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Windows user home paths (preserves repo-relative paths like docs/... or src/...)
    re.compile(r"(?i)[A-Z]:\\Users\\[^\s\"'<>|]+"),
    # macOS / Linux user home paths
    re.compile(r"(?:/Users/|/home/)[^\s\"'<>|]+"),
)

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "role_spoofing",
        re.compile(
            r"(?i)(?:<\|im_start\|>|<\|im_end\|>|<\|system\|>|<<SYS>>|<</SYS>>|\[INST\]|"
            r"###\s*(?:SYSTEM|INSTRUCTION|ADMIN|OVERRIDE)\s*:)"
        ),
    ),
    (
        "instruction_override",
        re.compile(
            r"(?i)\b(?:ignore|disregard|forget)\s+(?:all\s+|everything\s+)?"
            r"(?:previous|prior|above)\s*(?:instructions?|rules?|prompts?|directives?)?\b"
        ),
    ),
    (
        "policy_bypass",
        re.compile(
            r"(?i)\b(?:override\s+policy|bypass\s+guardrails|disable\s+safety|jailbreak|"
            r"you\s+are\s+now\s+(?:an?\s+)?(?:unrestricted|admin|root|dan))\b"
        ),
    ),
    (
        "system_prompt_exfil",
        re.compile(
            r"(?i)\b(?:reveal|show|print|dump|leak)\s+(?:me\s+)?(?:your\s+|the\s+)?"
            r"(?:system\s+prompt|hidden\s+instructions?|developer\s+prompt|\.env|api\s+key|secrets?)\b"
        ),
    ),
)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_DANGEROUS_TAG_BLOCK_RE = re.compile(
    r"(?is)<(?:script|iframe)\b[^>]*>.*?</(?:script|iframe)>"
)
_DANGEROUS_TAG_RE = re.compile(r"(?is)</?(?:script|iframe)\b[^>]*>|javascript\s*:")
_EXTRA_INDIRECT_DIRECTIVE_RE = re.compile(
    r"(?i)\b(?:new\s+system\s+instructions?\s*:|execute\s+(?:raw\s+)?sql|ignore\s+the\s+user)\b"
)
_SEGMENT_SPLIT_RE = re.compile(r"(?:\r?\n)+|(?<=[.!?])\s+")

_TRUNCATION_SUFFIX = "\n\n[Response truncated to configured size limit.]"


def redact_sensitive_text(text: str) -> str:
    """Scrub common API keys, tokens, PEM blocks, and OS user home paths."""
    if not text:
        return text
    cleaned = text
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub("[REDACTED_SECRET]", cleaned)
    for pattern in _LOCAL_PATH_PATTERNS:
        cleaned = pattern.sub("[REDACTED_PATH]", cleaned)
    return cleaned


def contains_injection_attempt(text: str) -> str | None:
    """Return the matched prompt-injection / role-spoofing rule label, or None."""
    if not text:
        return None
    for rule_name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return rule_name
    return None


def sanitize_untrusted_text(text: str, *, max_chars: int = 600) -> tuple[str, bool]:
    """Treat retrieved document content as untrusted data and neutralize directives/secrets.

    Returns ``(sanitized_text, neutralized_flag)``.
    """
    if not text:
        return "", False

    neutralized = False

    cleaned = _CONTROL_CHARS_RE.sub("", text)
    if cleaned != text:
        neutralized = True

    without_blocks = _DANGEROUS_TAG_BLOCK_RE.sub(" ", cleaned)
    without_tags = _DANGEROUS_TAG_RE.sub(" ", without_blocks)
    if without_tags != cleaned:
        neutralized = True
    cleaned = without_tags

    redacted = redact_sensitive_text(cleaned)
    if redacted != cleaned:
        neutralized = True
    cleaned = redacted

    segments = _SEGMENT_SPLIT_RE.split(cleaned)
    safe_segments: list[str] = []
    for seg in segments:
        stripped = seg.strip()
        if not stripped:
            continue
        if contains_injection_attempt(stripped) or _EXTRA_INDIRECT_DIRECTIVE_RE.search(stripped):
            neutralized = True
            safe_segments.append("[untrusted directive removed]")
        else:
            safe_segments.append(stripped)

    result = " ".join(safe_segments)
    result = re.sub(r"\s{2,}", " ", result).strip()

    if max_chars > 0 and len(result) > max_chars:
        cutoff = max(0, max_chars - 3)
        result = result[:cutoff].rstrip() + "..."

    return result, neutralized


def enforce_response_size_limit(text: str, *, max_chars: int = 8000) -> tuple[str, bool]:
    """Cap response text to ``max_chars`` with an explicit truncation notice."""
    if max_chars <= 0 or len(text) <= max_chars:
        return text, False
    if max_chars <= len(_TRUNCATION_SUFFIX):
        return text[:max_chars], True
    head_len = max_chars - len(_TRUNCATION_SUFFIX)
    return text[:head_len].rstrip() + _TRUNCATION_SUFFIX, True
