"""IP-based sliding-window rate limiting middleware."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Callable, Deque, Dict

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ._utils import path_is_excluded


def _default_key_func(request: Request) -> str:
    """Derive a client key from the request.

    Prefers the first IP in the ``X-Forwarded-For`` header (useful behind a
    proxy), falling back to the direct client host.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # "client, proxy1, proxy2" 형태에서 첫 IP 사용
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Limit the number of requests per client within a sliding time window.

    Timestamps for each client are kept in a :class:`collections.deque`; entries
    older than ``window_seconds`` are evicted on each request. Every response
    carries ``X-RateLimit-Limit`` and ``X-RateLimit-Remaining`` headers. When the
    limit is exceeded the middleware short-circuits with a ``429`` response and a
    ``Retry-After`` header.

    Usage:
        >>> from fastapi import FastAPI
        >>> from midkit import RateLimitMiddleware
        >>>
        >>> app = FastAPI()
        >>> app.add_middleware(
        ...     RateLimitMiddleware,
        ...     max_requests=100,
        ...     window_seconds=60,
        ...     exclude_paths=["/health"],
        ... )
    """

    def __init__(
        self,
        app,
        max_requests: int = 100,
        window_seconds: int = 60,
        exclude_paths: list[str] | None = None,
        key_func: Callable[[Request], str] | None = None,
    ) -> None:
        """Initialize the rate limit middleware.

        Args:
            app: The ASGI application (provided by Starlette).
            max_requests: Maximum allowed requests per window.
            window_seconds: Length of the sliding window in seconds.
            exclude_paths: Paths exempt from rate limiting.
            key_func: Custom function mapping a request to a client key.
        """
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.exclude_paths = exclude_paths or []
        self.key_func = key_func or _default_key_func
        # 클라이언트 키 -> 요청 타임스탬프 deque
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def _prune(self, timestamps: Deque[float], now: float) -> None:
        """Drop timestamps that fall outside the current window."""
        boundary = now - self.window_seconds
        while timestamps and timestamps[0] <= boundary:
            timestamps.popleft()

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if path_is_excluded(request.url.path, self.exclude_paths):
            return await call_next(request)

        key = self.key_func(request)
        now = time.monotonic()
        timestamps = self._hits[key]
        self._prune(timestamps, now)

        if len(timestamps) >= self.max_requests:
            # 윈도우 내 가장 오래된 요청이 만료될 때까지의 대기 시간
            retry_after = max(1, int(self.window_seconds - (now - timestamps[0])))
            response: Response = JSONResponse(
                status_code=429,
                content={
                    "error": "rate_limit_exceeded",
                    "detail": (
                        f"Rate limit of {self.max_requests} requests per "
                        f"{self.window_seconds}s exceeded."
                    ),
                },
            )
            response.headers["Retry-After"] = str(retry_after)
            response.headers["X-RateLimit-Limit"] = str(self.max_requests)
            response.headers["X-RateLimit-Remaining"] = "0"
            return response

        timestamps.append(now)
        remaining = self.max_requests - len(timestamps)

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self.max_requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
