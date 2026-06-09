"""Example: applying all three middlewares to a single FastAPI app.

Run with::

    uvicorn examples.basic_usage:app --reload

Middleware ordering note
------------------------
FastAPI/Starlette wraps middleware as an onion. The middleware added *last*
sits on the *outside* (it sees the request first and the response last).

We add them in this order:

    1. ResponseWrapperMiddleware   (added first  -> innermost)
    2. RateLimitMiddleware
    3. RequestLoggerMiddleware     (added last   -> outermost)

So a request flows:  Logger -> RateLimit -> Wrapper -> route handler
and the response flows back: route -> Wrapper -> RateLimit -> Logger.

ResponseWrapper is innermost so it wraps the handler's raw output *before*
RateLimit attaches its headers and before the Logger records the final status.
"""

from fastapi import FastAPI, HTTPException

from midkit import (
    RateLimitMiddleware,
    RequestLoggerMiddleware,
    ResponseWrapperMiddleware,
)

app = FastAPI(title="midkit demo")

# 추가 순서가 곧 적용 순서 (나중에 추가한 것이 바깥쪽).
# ResponseWrapper 를 가장 먼저 추가해 가장 안쪽에서 응답을 먼저 감싼다.
app.add_middleware(ResponseWrapperMiddleware, exclude_paths=["/raw"])
app.add_middleware(
    RateLimitMiddleware,
    max_requests=10,
    window_seconds=60,
    exclude_paths=["/health"],
)
app.add_middleware(
    RequestLoggerMiddleware,
    exclude_paths=["/health"],
    log_body=True,
)


@app.get("/health")
def health() -> dict:
    """Excluded from logging, rate limiting and wrapping side effects."""
    return {"status": "ok"}


@app.get("/users/{user_id}")
def get_user(user_id: int) -> dict:
    if user_id == 0:
        raise HTTPException(status_code=404, detail="User not found")
    return {"id": user_id, "name": f"user-{user_id}"}


@app.get("/raw")
def raw() -> dict:
    """Returned without the standard envelope (excluded from wrapping)."""
    return {"raw": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
