"""Response standardization middleware."""

from __future__ import annotations

import json
from http import HTTPStatus

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ._utils import path_is_excluded

# OpenAPI/문서 경로는 기본적으로 래핑하지 않는다
_DEFAULT_EXCLUDED = ["/docs", "/redoc", "/openapi.json"]

# 표준 포맷을 식별하는 키 집합
_ENVELOPE_KEYS = {"success", "data", "error"}


class ResponseWrapperMiddleware(BaseHTTPMiddleware):
    """Wrap JSON responses in a standard ``{success, data, error}`` envelope.

    Successful responses become::

        {"success": true, "data": <original>, "error": null}

    Error responses (4xx/5xx, when ``wrap_errors`` is True) become::

        {"success": false, "data": null,
         "error": {"code": <status>, "message": <reason>}}

    Only ``application/json`` responses are wrapped; HTML, files and other
    content types pass through untouched. Responses that already carry the
    envelope keys are left as-is to avoid double wrapping.

    Usage:
        >>> from fastapi import FastAPI
        >>> from midkit import ResponseWrapperMiddleware
        >>>
        >>> app = FastAPI()
        >>> app.add_middleware(
        ...     ResponseWrapperMiddleware,
        ...     exclude_paths=["/raw"],
        ... )
    """

    def __init__(
        self,
        app,
        exclude_paths: list[str] | None = None,
        wrap_errors: bool = True,
    ) -> None:
        """Initialize the response wrapper middleware.

        Args:
            app: The ASGI application (provided by Starlette).
            exclude_paths: Paths returned without wrapping (added to the
                built-in docs/openapi exclusions).
            wrap_errors: When True, 4xx/5xx responses are wrapped too.
        """
        super().__init__(app)
        self.exclude_paths = (exclude_paths or []) + _DEFAULT_EXCLUDED
        self.wrap_errors = wrap_errors

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if path_is_excluded(request.url.path, self.exclude_paths):
            return await call_next(request)

        response = await call_next(request)

        content_type = response.headers.get("content-type", "")
        if "application/json" not in content_type:
            # JSON 이 아닌 응답(HTML, 파일, 스트리밍 등)은 그대로 통과
            return response

        is_error = response.status_code >= 400
        if is_error and not self.wrap_errors:
            return response

        # StreamingResponse 의 body_iterator 를 소비해 원본 바이트를 모은다
        body = b""
        async for chunk in response.body_iterator:
            if isinstance(chunk, str):
                chunk = chunk.encode("utf-8")
            body += chunk

        try:
            payload = json.loads(body) if body else None
        except json.JSONDecodeError:
            # 파싱 불가한 JSON 은 원본 유지하기 위해 그대로 재전송
            return Response(
                content=body,
                status_code=response.status_code,
                headers=self._passthrough_headers(response),
                media_type=content_type,
            )

        # 이미 표준 포맷이면 중복 래핑하지 않는다
        if isinstance(payload, dict) and _ENVELOPE_KEYS.issubset(payload.keys()):
            wrapped = payload
        elif is_error:
            wrapped = {
                "success": False,
                "data": None,
                "error": {
                    "code": response.status_code,
                    "message": self._error_message(payload, response.status_code),
                },
            }
        else:
            wrapped = {"success": True, "data": payload, "error": None}

        return JSONResponse(
            content=wrapped,
            status_code=response.status_code,
            headers=self._passthrough_headers(response),
        )

    @staticmethod
    def _passthrough_headers(response: Response) -> dict[str, str]:
        """Copy headers except those that the new response recomputes."""
        skip = {"content-length", "content-type"}
        return {
            key: value
            for key, value in response.headers.items()
            if key.lower() not in skip
        }

    @staticmethod
    def _error_message(payload: object, status_code: int) -> str:
        """Derive a human-readable error message from the payload."""
        if isinstance(payload, dict):
            detail = payload.get("detail") or payload.get("message")
            if isinstance(detail, str):
                return detail
        try:
            return HTTPStatus(status_code).phrase
        except ValueError:
            return "Error"
