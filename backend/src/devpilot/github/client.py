"""Async GitHub REST client: auth, versioning, retries, rate limits, pagination."""

import asyncio
import logging
import time
from collections.abc import Mapping
from typing import Any

import httpx

from devpilot.config import Settings
from devpilot.core.exceptions import (
    Conflict,
    NotFound,
    PermissionDenied,
    RateLimited,
    UpstreamError,
    ValidationFailed,
)
from devpilot.core.security import redact

logger = logging.getLogger(__name__)

API_VERSION = "2022-11-28"
MAX_RATE_LIMIT_WAIT = 30.0
_TRANSIENT = {500, 502, 503, 504}


class GitHubClient:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        backoff: float = 0.5,
    ) -> None:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "devpilot-ai",
        }
        if settings.github_token:
            headers["Authorization"] = f"Bearer {settings.github_token.get_secret_value()}"
        self._max_retries = settings.github_max_retries
        self._backoff = backoff
        self._http = httpx.AsyncClient(
            base_url=settings.github_api_url,
            headers=headers,
            timeout=settings.github_timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json: Any = None,
        accept: str | None = None,
    ) -> httpx.Response:
        # Only idempotent reads are retried: replaying a POST could duplicate a write.
        retries = self._max_retries if method == "GET" else 0
        headers = {"Accept": accept} if accept else None
        attempt = 0
        while True:
            try:
                response = await self._http.request(
                    method, path, params=params, json=json, headers=headers
                )
            except httpx.TransportError as exc:
                if attempt >= retries:
                    raise UpstreamError(f"GitHub unreachable: {type(exc).__name__}") from exc
                await asyncio.sleep(self._backoff * 2**attempt)
                attempt += 1
                continue

            logger.debug(
                "github request",
                extra={"method": method, "path": path, "status": response.status_code},
            )
            wait = self._rate_limit_wait(response)
            if wait is not None:
                if attempt >= retries or wait > MAX_RATE_LIMIT_WAIT:
                    raise RateLimited(f"GitHub rate limit reached; retry in {int(wait)}s")
                await asyncio.sleep(wait)
                attempt += 1
                continue
            if response.status_code in _TRANSIENT and attempt < retries:
                await asyncio.sleep(self._backoff * 2**attempt)
                attempt += 1
                continue
            self._raise_for_status(response)
            return response

    @staticmethod
    def _rate_limit_wait(response: httpx.Response) -> float | None:
        if response.status_code not in (403, 429):
            return None
        if retry_after := response.headers.get("retry-after"):
            return float(retry_after)
        if response.headers.get("x-ratelimit-remaining") == "0":
            reset = float(response.headers.get("x-ratelimit-reset", "0"))
            return max(reset - time.time(), 0.0)
        return 60.0 if response.status_code == 429 else None

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        status = response.status_code
        if status < 400:
            return
        try:
            detail = str(response.json().get("message", ""))
        except (ValueError, AttributeError):
            detail = ""
        message = redact(f"GitHub {status}: {detail or response.reason_phrase}")
        if status in (401, 403):
            raise PermissionDenied(message)
        if status == 404:
            raise NotFound(message)
        if status == 409:
            raise Conflict(message)
        if status == 422:
            raise ValidationFailed(message)
        raise UpstreamError(message)

    async def get_json(self, path: str, **params: Any) -> Any:
        clean = {k: v for k, v in params.items() if v is not None}
        return (await self.request("GET", path, params=clean or None)).json()

    async def paginate(
        self, path: str, *, limit: int = 100, items_key: str | None = None, **params: Any
    ) -> list[Any]:
        """Follow Link headers until ``limit`` items have been collected."""
        results: list[Any] = []
        query: dict[str, Any] | None = {k: v for k, v in params.items() if v is not None}
        assert query is not None
        query["per_page"] = min(limit, 100)
        url = path
        while url and len(results) < limit:
            response = await self.request("GET", url, params=query)
            body = response.json()
            results.extend(body[items_key] if items_key else body)
            next_url = response.links.get("next", {}).get("url", "")
            # Never send the token to a host other than the configured API.
            if next_url and not next_url.startswith(str(self._http.base_url).rstrip("/")):
                raise UpstreamError("GitHub pagination pointed at an unexpected host")
            url, query = next_url, None
        return results[:limit]
