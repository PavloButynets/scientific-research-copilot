"""Shared HTTP client helpers with timeouts and retry policies for external APIs."""

from __future__ import annotations

import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from app.core.config import get_settings

USER_AGENT = "ScientificResearchCopilot/0.1 (academic research prototype)"


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in (429, 500, 502, 503, 504)
    return False


async def get_json_with_retry(
    client: httpx.AsyncClient, url: str, *, params: dict | None = None, headers: dict | None = None
) -> dict:
    s = get_settings()
    async for attempt in AsyncRetrying(
        stop=stop_after_attempt(s.http_max_retries),
        wait=wait_exponential_jitter(multiplier=0.5, max=8.0),
        retry=retry_if_exception(_is_retryable),
        reraise=True,
    ):
        with attempt:
            resp = await client.get(url, params=params, headers=headers)
            resp.raise_for_status()
            return resp.json()
    raise RuntimeError("unreachable")  # pragma: no cover


def make_client(timeout: float | None = None) -> httpx.AsyncClient:
    s = get_settings()
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout or s.http_timeout_s, connect=10.0),
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    )
