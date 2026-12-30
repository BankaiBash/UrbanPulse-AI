"""Resilient HTTP client helper with retries, exponential backoff, and throttling."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from urbanpulse.common.logging_utils import get_logger, log_event

logger = get_logger("urbanpulse.ingestion.http")

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class HttpRequestError(RuntimeError):
    """Raised when an external HTTP request fails after retries."""


def fetch_json_with_retry(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 60.0,
    max_retries: int = 3,
    backoff_seconds: float = 1.0,
    throttle_seconds: float = 0.0,
    client: httpx.Client | None = None,
) -> dict[str, Any] | list[Any]:
    """Perform a GET request returning JSON with retry/backoff and safe logging.

    Never logs HTTP header values so API credentials cannot leak.
    """
    if throttle_seconds > 0:
        time.sleep(throttle_seconds)

    owns_client = client is None
    http_client = client or httpx.Client(timeout=timeout)
    last_error: str = "Unknown error"

    try:
        for attempt in range(1, max_retries + 1):
            try:
                response = http_client.get(url, params=params, headers=headers)
                if response.status_code in RETRYABLE_STATUS_CODES:
                    last_error = f"HTTP {response.status_code} from {url}"
                    if attempt < max_retries:
                        retry_after = response.headers.get("Retry-After") or response.headers.get("x-ratelimit-reset")
                        wait = backoff_seconds * (2 ** (attempt - 1))
                        if retry_after is not None:
                            try:
                                wait = max(wait, min(60.0, float(retry_after)))
                            except ValueError:
                                pass
                        log_event(
                            logger,
                            logging.WARNING,
                            "http_retryable_status",
                            url=url,
                            status_code=response.status_code,
                            attempt=attempt,
                            wait_seconds=wait,
                        )
                        time.sleep(wait)
                        continue
                    raise HttpRequestError(last_error)

                response.raise_for_status()
                remaining = response.headers.get("x-ratelimit-remaining")
                if remaining is not None:
                    try:
                        if int(remaining) <= 2:
                            time.sleep(max(1.0, throttle_seconds * 4.0))
                    except ValueError:
                        pass
                return response.json()
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                if attempt < max_retries:
                    wait = backoff_seconds * (2 ** (attempt - 1))
                    log_event(
                        logger,
                        logging.WARNING,
                        "http_transport_retry",
                        url=url,
                        attempt=attempt,
                        wait_seconds=wait,
                        error=last_error,
                    )
                    time.sleep(wait)
                    continue
                raise HttpRequestError(
                    f"Request failed after {max_retries} attempts for {url}: {last_error}"
                ) from exc
            except httpx.HTTPStatusError as exc:
                raise HttpRequestError(
                    f"Non-retryable HTTP {exc.response.status_code} for {url}"
                ) from exc
    finally:
        if owns_client:
            http_client.close()

    raise HttpRequestError(f"Request failed for {url}: {last_error}")
