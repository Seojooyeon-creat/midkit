"""Tests for the FastAPI middleware collection."""

from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient

from midkit import (
    RateLimitMiddleware,
    RequestLoggerMiddleware,
    ResponseWrapperMiddleware,
)


# --------------------------------------------------------------------------- #
# RequestLoggerMiddleware
# --------------------------------------------------------------------------- #
def test_logger_logs_basic_request(caplog: pytest.LogCaptureFixture) -> None:
    app = FastAPI()
    app.add_middleware(RequestLoggerMiddleware)

    @app.get("/hello")
    def hello() -> dict:
        return {"msg": "hi"}

    client = TestClient(app)
    with caplog.at_level(logging.INFO, logger="midkit.logger"):
        resp = client.get("/hello")

    assert resp.status_code == 200
    assert any("GET /hello -> 200" in rec.message for rec in caplog.records)


def test_logger_skips_excluded_path(caplog: pytest.LogCaptureFixture) -> None:
    app = FastAPI()
    app.add_middleware(RequestLoggerMiddleware, exclude_paths=["/health"])

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    client = TestClient(app)
    with caplog.at_level(logging.INFO, logger="midkit.logger"):
        client.get("/health")

    assert not any("/health" in rec.message for rec in caplog.records)


def test_logger_warns_on_error_status(caplog: pytest.LogCaptureFixture) -> None:
    app = FastAPI()
    app.add_middleware(RequestLoggerMiddleware)

    @app.get("/boom")
    def boom() -> dict:
        raise HTTPException(status_code=404, detail="nope")

    client = TestClient(app)
    with caplog.at_level(logging.INFO, logger="midkit.logger"):
        client.get("/boom")

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("-> 404" in r.message for r in warnings)


def test_logger_includes_body_preview(caplog: pytest.LogCaptureFixture) -> None:
    app = FastAPI()
    app.add_middleware(RequestLoggerMiddleware, log_body=True)

    @app.post("/echo")
    async def echo(payload: dict) -> dict:
        return payload

    client = TestClient(app)
    with caplog.at_level(logging.INFO, logger="midkit.logger"):
        resp = client.post("/echo", json={"name": "alice"})

    # 다운스트림이 body 를 정상적으로 읽을 수 있어야 한다
    assert resp.json() == {"name": "alice"}
    assert any("body=" in rec.message for rec in caplog.records)


# --------------------------------------------------------------------------- #
# RateLimitMiddleware
# --------------------------------------------------------------------------- #
def _rate_limited_client(**kwargs) -> TestClient:
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware, **kwargs)

    @app.get("/ping")
    def ping() -> dict:
        return {"pong": True}

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    return TestClient(app)


def test_rate_limit_allows_within_limit() -> None:
    client = _rate_limited_client(max_requests=3, window_seconds=60)
    for _ in range(3):
        assert client.get("/ping").status_code == 200


def test_rate_limit_blocks_over_limit() -> None:
    client = _rate_limited_client(max_requests=2, window_seconds=60)
    assert client.get("/ping").status_code == 200
    assert client.get("/ping").status_code == 200
    resp = client.get("/ping")
    assert resp.status_code == 429
    body = resp.json()
    assert body["error"] == "rate_limit_exceeded"
    assert "detail" in body
    assert "Retry-After" in resp.headers


def test_rate_limit_headers_present() -> None:
    client = _rate_limited_client(max_requests=5, window_seconds=60)
    resp = client.get("/ping")
    assert resp.headers["X-RateLimit-Limit"] == "5"
    assert resp.headers["X-RateLimit-Remaining"] == "4"


def test_rate_limit_excluded_path_not_limited() -> None:
    client = _rate_limited_client(
        max_requests=1, window_seconds=60, exclude_paths=["/health"]
    )
    for _ in range(5):
        assert client.get("/health").status_code == 200


def test_rate_limit_custom_key_func() -> None:
    # 모든 요청을 동일 키로 묶으면 max_requests 이후 차단되어야 한다
    client = _rate_limited_client(
        max_requests=1, window_seconds=60, key_func=lambda req: "shared"
    )
    assert client.get("/ping").status_code == 200
    assert client.get("/ping").status_code == 429


# --------------------------------------------------------------------------- #
# ResponseWrapperMiddleware
# --------------------------------------------------------------------------- #
def _wrapped_app(**kwargs) -> FastAPI:
    app = FastAPI()
    app.add_middleware(ResponseWrapperMiddleware, **kwargs)

    @app.get("/item")
    def item() -> dict:
        return {"id": 1, "name": "widget"}

    @app.get("/missing")
    def missing() -> dict:
        raise HTTPException(status_code=404, detail="Item not found")

    @app.get("/already")
    def already() -> dict:
        return {"success": True, "data": {"x": 1}, "error": None}

    @app.get("/page", response_class=HTMLResponse)
    def page() -> str:
        return "<h1>hello</h1>"

    @app.get("/raw")
    def raw() -> dict:
        return {"untouched": True}

    return app


def test_wrapper_wraps_success() -> None:
    client = TestClient(_wrapped_app())
    resp = client.get("/item")
    assert resp.status_code == 200
    assert resp.json() == {
        "success": True,
        "data": {"id": 1, "name": "widget"},
        "error": None,
    }


def test_wrapper_wraps_error() -> None:
    client = TestClient(_wrapped_app())
    resp = client.get("/missing")
    assert resp.status_code == 404
    body = resp.json()
    assert body["success"] is False
    assert body["data"] is None
    assert body["error"] == {"code": 404, "message": "Item not found"}


def test_wrapper_does_not_double_wrap() -> None:
    client = TestClient(_wrapped_app())
    resp = client.get("/already")
    assert resp.json() == {"success": True, "data": {"x": 1}, "error": None}


def test_wrapper_passes_non_json() -> None:
    client = TestClient(_wrapped_app())
    resp = client.get("/page")
    assert resp.status_code == 200
    assert resp.text == "<h1>hello</h1>"
    assert "text/html" in resp.headers["content-type"]


def test_wrapper_excluded_path_returns_raw() -> None:
    client = TestClient(_wrapped_app(exclude_paths=["/raw"]))
    resp = client.get("/raw")
    assert resp.json() == {"untouched": True}


def test_wrapper_errors_not_wrapped_when_disabled() -> None:
    client = TestClient(_wrapped_app(wrap_errors=False))
    resp = client.get("/missing")
    assert resp.status_code == 404
    # wrap_errors=False 이면 FastAPI 기본 에러 포맷 유지
    assert resp.json() == {"detail": "Item not found"}
