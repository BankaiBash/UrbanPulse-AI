"""M10.9 — FastAPI router for the Urban Intelligence Assistant (/api/v1/assistant)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.schemas.assistant import (
    AssistantCapabilitiesResponse,
    AssistantDocsSearchRequest,
    AssistantDocsSearchResponse,
    AssistantQueryRequest,
    AssistantQueryResponse,
    AssistantStatusResponse,
)
from app.services import assistant_service
from app.services.assistant_service import (
    AssistantBusyError,
    AssistantRateLimitError,
    AssistantTimeoutError,
    AssistantUnavailableError,
)
from urbanpulse.assistant.security import redact_sensitive_text

router = APIRouter(prefix="/api/v1/assistant", tags=["assistant"])


def _error_response(
    status_code: int,
    *,
    detail: str,
    error_code: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": redact_sensitive_text(detail),
            "error_code": error_code,
            "details": details or {},
        },
        headers=headers,
    )


def _execute[T](fn: Callable[[], T]) -> T | JSONResponse:
    try:
        return fn()
    except AssistantRateLimitError as exc:
        return _error_response(
            429,
            detail=exc.message,
            error_code=exc.code,
            details={"retry_after_seconds": exc.retry_after_seconds},
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )
    except AssistantBusyError as exc:
        return _error_response(429, detail=exc.message, error_code=exc.code)
    except AssistantTimeoutError as exc:
        return _error_response(504, detail=exc.message, error_code=exc.code)
    except AssistantUnavailableError as exc:
        return _error_response(503, detail=exc.message, error_code=exc.code)


def _request_id(request: Request) -> str:
    return request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"


def _client_id(request: Request) -> str:
    if request.client is not None and request.client.host:
        return request.client.host
    return "unknown"


@router.get(
    "/status",
    response_model=AssistantStatusResponse,
    summary="Assistant Runtime Status (No Secrets or Local Paths)",
)
def assistant_status() -> AssistantStatusResponse | JSONResponse:
    return _execute(assistant_service.get_status)


@router.get(
    "/capabilities",
    response_model=AssistantCapabilitiesResponse,
    summary="Supported Read-Only Tools, Capabilities & Refusal Taxonomy",
)
def assistant_capabilities() -> AssistantCapabilitiesResponse | JSONResponse:
    return _execute(assistant_service.get_capabilities)


@router.post(
    "/query",
    response_model=AssistantQueryResponse,
    summary="Submit Grounded Urban Intelligence Question",
)
def assistant_query(
    body: AssistantQueryRequest,
    request: Request,
) -> AssistantQueryResponse | JSONResponse:
    rid = _request_id(request)
    cid = _client_id(request)
    return _execute(lambda: assistant_service.handle_query(body, request_id=rid, client_id=cid))


@router.post(
    "/docs/search",
    response_model=AssistantDocsSearchResponse,
    summary="Search Indexed UrbanPulse Documentation Passages",
)
def assistant_docs_search(
    body: AssistantDocsSearchRequest,
    request: Request,
) -> AssistantDocsSearchResponse | JSONResponse:
    rid = _request_id(request)
    cid = _client_id(request)
    return _execute(lambda: assistant_service.search_docs(body, request_id=rid, client_id=cid))
