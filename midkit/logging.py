"""Request/response logging middleware."""

from __future__ import annotations

import logging
import time
from logging import Logger

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from ._utils import path_is_excluded

LOGGER_NAME = "midkit.logger"


class RequestLoggerMiddleware(BaseHTTPMiddleware):
    """Log method, path, status code and elapsed time for every request.

    Responses with a 4xx/5xx status are logged at ``WARNING`` level, everything
    else at ``INFO``. When ``log_body`` is enabled the first 200 characters of
    the request body are included in the log line.

    Usage:
        >>> from fastapi import FastAPI
        >>> from midkit import RequestLoggerMiddleware
        >>>
        >>> app = FastAPI()
        >>> app.add_middleware(
        ...     RequestLoggerMiddleware,
        ...     exclude_paths=["/health"],
        ...     log_body=True,
        ... )
    """

    def __init__(
        self,
        app,
        exclude_paths: list[str] | None = None,
        log_body: bool = False,
        logger_instance: Logger | None = None,
    ) -> None:
        """Initialize the logging middleware.

        Args:
            app: The ASGI application (provided by Starlette).
            exclude_paths: Paths that should not be logged.
            log_body: When True, log up to the first 200 chars of the body.
            logger_instance: Custom logger; defaults to the library logger.
        """
        super().__init__(app)
        self.exclude_paths = exclude_paths or []
        self.log_body = log_body
        self.logger = logger_instance or logging.getLogger(LOGGER_NAME)

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if path_is_excluded(request.url.path, self.exclude_paths):
            return await call_next(request)

        body_preview = ""
        if self.log_body:
            # body() 결과는 _CachedRequest 가 캐시하므로 다운스트림에서 재사용 가능
            raw = await request.body()
            if raw:
                body_preview = raw[:200].decode("utf-8", errors="replace")

        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000

        level = logging.WARNING if response.status_code >= 400 else logging.INFO
        message = "%s %s -> %d (%.2fms)" % (
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        if body_preview:
            message += " body=%r" % body_preview

        self.logger.log(level, message)
        return response
