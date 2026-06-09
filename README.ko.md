# midkit

[English](README.md) | **한국어**

[FastAPI](https://fastapi.tiangolo.com/)를 위한 가볍고 재사용 가능한 미들웨어 모음입니다.
FastAPI/Starlette 외에 추가 런타임 의존성이 없으며, 나머지는 전부 표준 라이브러리만 사용합니다.

## 기능

| 미들웨어                     | 설명                                                                  |
| --------------------------- | --------------------------------------------------------------------- |
| `RequestLoggerMiddleware`   | 요청마다 method, path, status code, 응답시간(ms)을 로깅합니다.        |
| `RateLimitMiddleware`       | IP 기반 슬라이딩 윈도우 요청 제한 (`429` + rate-limit 헤더).          |
| `ResponseWrapperMiddleware` | JSON 응답을 `{success, data, error}` 표준 포맷으로 감쌉니다.          |

## 설치

```bash
pip install midkit
```

## 빠른 시작 (Quick Start)

```python
from fastapi import FastAPI
from midkit import (
    RequestLoggerMiddleware,
    RateLimitMiddleware,
    ResponseWrapperMiddleware,
)

app = FastAPI()

# 추가 순서가 곧 적용 순서: 나중에 추가한 것이 바깥쪽(요청을 먼저 받음).
# ResponseWrapper 를 먼저 추가해 가장 안쪽에서 응답을 먼저 감싼다.
app.add_middleware(ResponseWrapperMiddleware)
app.add_middleware(RateLimitMiddleware, max_requests=100, window_seconds=60)
app.add_middleware(RequestLoggerMiddleware, exclude_paths=["/health"])


@app.get("/hello")
def hello():
    return {"msg": "hi"}
```

> **적용 순서가 중요합니다.** FastAPI는 미들웨어를 양파 껍질처럼 감쌉니다. *나중에*
> 추가한 미들웨어가 *바깥쪽*에 위치합니다. `ResponseWrapperMiddleware`를 가장 먼저
> 추가해 가장 안쪽 계층에 두면, 다른 미들웨어가 실행되기 전에 핸들러의 원본 응답을
> 먼저 감쌀 수 있습니다. [`examples/basic_usage.py`](examples/basic_usage.py) 참고.

세 미들웨어 모두 `exclude_paths` 옵션을 공통으로 가지며, 정확한 경로, 접두사(`/api`),
shell 스타일 글로브(`/static/*`)를 지원합니다.

---

## `RequestLoggerMiddleware`

요청마다 한 줄씩 로깅합니다. 4xx/5xx 응답은 `WARNING`, 그 외에는 `INFO` 레벨로
기록합니다. 로거 이름은 `midkit.logger`입니다.

| 옵션              | 타입              | 기본값  | 설명                                              |
| ----------------- | ----------------- | ------- | ------------------------------------------------- |
| `exclude_paths`   | `list[str]`       | `[]`    | 로깅하지 않을 경로.                               |
| `log_body`        | `bool`            | `False` | 요청 body 앞 200자까지 로깅.                      |
| `logger_instance` | `Logger \| None`  | `None`  | 사용자 지정 로거. 기본값은 라이브러리 로거.        |

```python
app.add_middleware(
    RequestLoggerMiddleware,
    exclude_paths=["/health", "/metrics"],
    log_body=True,
)
```

로그 예시:

```
INFO  midkit.logger  GET /hello -> 200 (1.23ms)
```

> **로그를 보려면 로깅을 설정해야 합니다.** 이 미들웨어는 2xx/3xx는 `INFO`, 4xx/5xx는
> `WARNING`으로 로깅하지만, 파이썬 root 로거의 기본 레벨이 `WARNING`이고 핸들러가
> 붙어있지 않아서 — 기본 상태에서는 4xx/5xx 줄만 보이거나 아예 아무것도 안 보일 수
> 있습니다. 시작 시 한 번 로깅을 설정하면 모든 요청을 볼 수 있습니다:
>
> ```python
> import logging
>
> # 모든 요청(INFO 포함)을 보려면 레벨을 INFO 로 낮춘다
> logging.basicConfig(level=logging.INFO)
> ```
>
> 이미 Uvicorn/Gunicorn으로 실행 중이라면 자체 핸들러가 설정돼 있으므로, 보통은
> midkit 로거의 레벨만 낮추면 됩니다:
>
> ```python
> logging.getLogger("midkit.logger").setLevel(logging.INFO)
> ```

---

## `RateLimitMiddleware`

클라이언트별로 키를 매기는 슬라이딩 윈도우 제한기입니다. 타임스탬프는 `deque`에
저장되며 요청마다 윈도우 밖 항목을 정리합니다.

| 옵션             | 타입                                   | 기본값  | 설명                                         |
| ---------------- | -------------------------------------- | ------- | -------------------------------------------- |
| `max_requests`   | `int`                                  | `100`   | 윈도우당 허용 최대 요청 수.                  |
| `window_seconds` | `int`                                  | `60`    | 윈도우 길이(초).                             |
| `exclude_paths`  | `list[str]`                            | `[]`    | 제한에서 제외할 경로.                        |
| `key_func`       | `Callable[[Request], str] \| None`     | `None`  | 사용자 지정 클라이언트 키. 기본값은 IP.       |

기본적으로 클라이언트 키는 `X-Forwarded-For`의 첫 IP를 사용하며, 없으면
`request.client.host`로 대체합니다.

모든 응답에 다음 헤더가 포함됩니다:

```
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 97
```

한도를 초과하면 `429`로 거부됩니다:

```json
{
  "error": "rate_limit_exceeded",
  "detail": "Rate limit of 100 requests per 60s exceeded."
}
```

또한 언제 다시 시도하면 되는지 알려주는 `Retry-After` 헤더가 추가됩니다.

---

## `ResponseWrapperMiddleware`

`application/json` 응답을 표준 포맷으로 감쌉니다. JSON이 아닌 응답(HTML, 파일,
스트리밍)은 그대로 통과하며, `/docs`, `/redoc`, `/openapi.json`은 기본적으로
제외됩니다.

| 옵션            | 타입        | 기본값  | 설명                                             |
| --------------- | ----------- | ------- | ------------------------------------------------ |
| `exclude_paths` | `list[str]` | `[]`    | 래핑하지 않고 반환할 추가 경로.                   |
| `wrap_errors`   | `bool`      | `True`  | 4xx/5xx 응답도 함께 래핑할지 여부.               |

성공 응답:

```json
{ "success": true, "data": { "id": 1, "name": "widget" }, "error": null }
```

에러 응답 (4xx/5xx):

```json
{ "success": false, "data": null, "error": { "code": 404, "message": "Not Found" } }
```

이미 `success`/`data`/`error` 키를 가진 응답은 중복 래핑을 막기 위해 그대로
통과시킵니다.

---

## 사용 예시

세 미들웨어를 함께 적용한 실행 가능한 전체 앱이
[`examples/basic_usage.py`](examples/basic_usage.py)에 있습니다. 다음과 같이 실행합니다:

```bash
pip install -e ".[dev]" uvicorn
uvicorn examples.basic_usage:app --reload
```

미들웨어는 다음처럼 적용돼 있습니다 (적용 순서 주의):

```python
# 추가 순서가 곧 적용 순서: 나중에 추가한 것이 바깥쪽.
app.add_middleware(ResponseWrapperMiddleware, exclude_paths=["/raw"])
app.add_middleware(RateLimitMiddleware, max_requests=10, window_seconds=60,
                   exclude_paths=["/health"])
app.add_middleware(RequestLoggerMiddleware, exclude_paths=["/health"], log_body=True)
```

### 성공 응답 (래핑 + rate-limit 헤더)

```bash
$ curl -i http://127.0.0.1:8000/users/1
HTTP/1.1 200 OK
x-ratelimit-limit: 10
x-ratelimit-remaining: 9
{"success":true,"data":{"id":1,"name":"user-1"},"error":null}
```

### 에러 응답 (에러도 래핑됨)

```bash
$ curl -i http://127.0.0.1:8000/users/0
HTTP/1.1 404 Not Found
{"success":false,"data":null,"error":{"code":404,"message":"User not found"}}
```

### 제외 경로 (래핑 없이 원본 그대로)

```bash
$ curl -s http://127.0.0.1:8000/raw
{"raw":true}
```

### Rate limit 초과

```bash
# max_requests=10 을 넘겨 연속 호출
$ for i in $(seq 1 12); do
    curl -s -o /dev/null -w "%{http_code} " http://127.0.0.1:8000/users/1
  done
200 200 200 200 200 200 200 200 200 200 429 429

$ curl -i http://127.0.0.1:8000/users/1
HTTP/1.1 429 Too Many Requests
retry-after: 42
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
{"error":"rate_limit_exceeded","detail":"Rate limit of 10 requests per 60s exceeded."}
```

### 요청 로그 출력

로깅을 설정하면 (위 안내 참고) 요청마다 한 줄씩 출력됩니다:

```
INFO     midkit.logger  GET /users/1 -> 200 (0.40ms)
WARNING  midkit.logger  GET /users/0 -> 404 (0.31ms)
```

---

## 개발 (Development)

```bash
pip install -e ".[dev]"
pytest tests/ -v
```

## 라이선스

[MIT](LICENSE)
