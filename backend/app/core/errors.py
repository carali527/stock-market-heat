"""統一錯誤格式（SPEC §8）：{"error": {"code", "message", "requestId"}}，訊息用中文。"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_id import get_request_id

_DEFAULT_MESSAGES = {
    400: "請求格式錯誤",
    404: "找不到資源",
    405: "不支援此操作",
    422: "請求內容不正確",
    429: "請求過於頻繁，請稍後再試",
    500: "伺服器發生錯誤，請稍後再試",
    503: "服務暫時無法使用，請稍後再試",
}

_DEFAULT_CODES = {
    400: "BAD_REQUEST",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
    500: "INTERNAL_ERROR",
    503: "SERVICE_UNAVAILABLE",
}


class ApiError(Exception):
    """在程式中主動回傳錯誤時使用，message 必須是給使用者看的中文。"""

    def __init__(self, status_code: int, code: str, message: str, headers: dict[str, str] | None = None):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers


def error_payload(code: str, message: str) -> dict[str, Any]:
    """統一錯誤格式的內容。WebSocket 被拒絕時也用它（先接受握手，再送出這個 JSON）。"""
    return {"error": {"code": code, "message": message, "requestId": get_request_id()}}


def error_response(status_code: int, code: str, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=error_payload(code, message), headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message, exc.headers)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        status = exc.status_code
        return error_response(
            status,
            _DEFAULT_CODES.get(status, "HTTP_ERROR"),
            _DEFAULT_MESSAGES.get(status, "請求失敗"),
            getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
        return error_response(422, "VALIDATION_ERROR", _DEFAULT_MESSAGES[422])

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, __: Exception) -> JSONResponse:
        return error_response(500, "INTERNAL_ERROR", _DEFAULT_MESSAGES[500])
