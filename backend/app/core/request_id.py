"""X-Request-ID：沿用前端帶來的值，沒有就由後端產生（SPEC §11.3）。"""

import logging
import re
import time
import uuid
from contextvars import ContextVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send

HEADER = "x-request-id"
_SAFE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def get_request_id() -> str | None:
    return _request_id.get()


def _incoming(scope: Scope) -> str:
    for key, value in scope.get("headers", []):
        if key.decode("latin-1") == HEADER:
            candidate = value.decode("latin-1").strip()
            if _SAFE.match(candidate):
                return candidate
    return uuid.uuid4().hex


access_log = logging.getLogger("access")


class RequestIdMiddleware:
    """設定 requestId，並在每個 HTTP 請求結束時寫一行 access log（SPEC §11.3）。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        request_id = _incoming(scope)
        token = _request_id.set(request_id)
        started = time.perf_counter()
        status: dict[str, int] = {}

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                message.setdefault("headers", [])
                message["headers"].append((b"x-request-id", request_id.encode("latin-1")))
            await send(message)

        try:
            await self.app(scope, receive, send_with_header)
        finally:
            if scope["type"] == "http":
                access_log.info(
                    "%s %s",
                    scope.get("method", ""),
                    scope.get("path", ""),
                    extra={
                        "fields": {
                            "stage": "http",
                            "method": scope.get("method", ""),
                            "path": scope.get("path", ""),
                            "status": status.get("code", 500),
                            "latencyMs": round((time.perf_counter() - started) * 1000, 1),
                        }
                    },
                )
            _request_id.reset(token)
