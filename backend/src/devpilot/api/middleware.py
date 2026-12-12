"""Local-API hardening: authentication, CSRF protection and rate limiting."""

import hmac
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from devpilot.config import Settings

CLIENT_HEADER = "x-devpilot-client"
_SAFE = {"GET", "HEAD", "OPTIONS"}
_PUBLIC = {"/api/health"}


def _refuse(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


class SecurityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        super().__init__(app)
        self._token = settings.api_token.get_secret_value() if settings.api_token else None
        self._limit = settings.rate_limit_per_minute
        self._hits: defaultdict[str, deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method == "OPTIONS":
            return await call_next(request)
        now = time.monotonic()
        hits = self._hits[request.client.host if request.client else "-"]
        while hits and hits[0] < now - 60:
            hits.popleft()
        if len(hits) >= self._limit:
            return _refuse(429, "rate_limited", "Too many requests")
        hits.append(now)

        # A custom header forces a CORS preflight, so other websites cannot post to us.
        if request.method not in _SAFE and CLIENT_HEADER not in request.headers:
            return _refuse(403, "permission_denied", f"Missing {CLIENT_HEADER} header")
        if self._token and request.url.path not in _PUBLIC:
            supplied = request.headers.get("authorization", "").removeprefix("Bearer ")
            if not hmac.compare_digest(supplied.encode(), self._token.encode()):
                return _refuse(401, "unauthorized", "A valid API token is required")
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response
