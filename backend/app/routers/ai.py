"""AI API（SPEC §8.4）。"""

import asyncio
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.request_id import get_request_id
from app.core.timeutil import market_status, now_taipei
from app.market.snapshots import ai_daily_path
from app.market.store import read_json
from app.routers.market import DateParam, Snapshots
from app.services import ai_screener, ai_stock
from app.services.ai_guard import AiGuard, check_origin, client_ip

router = APIRouter(prefix="/api/ai")


def _guard(request: Request) -> AiGuard:
    return request.app.state.ai_guard


@router.get("/market-daily")
def market_daily(snapshots: Snapshots, date: DateParam = None) -> dict[str, Any]:
    day = date or snapshots.latest().date
    if day not in snapshots.dates():
        raise ApiError(404, "NOT_FOUND", "查無該日資料")
    ai = read_json(snapshots.store, ai_daily_path(day))
    if not ai:
        return {"date": day, "status": "pending", "sections": []}
    if ai.get("status") != "ready":
        return {"date": day, "status": "failed", "sections": []}
    return {"date": day, "status": "ready", "sections": ai["sections"]}


@router.get("/quota")
def quota(request: Request) -> dict[str, Any]:
    """不扣次數，也不受 AI 限流限制。"""
    return _guard(request).quota(client_ip(request))


@router.post("/stock")
async def stock(request: Request, snapshots: Snapshots) -> StreamingResponse:
    settings = get_settings()
    check_origin(request, settings.public_origin)
    if request.app.state.ai_stream is None:
        raise ApiError(503, "SERVICE_UNAVAILABLE", "AI 解讀尚未設定，請稍後再試")
    try:
        body = await request.json()
    except ValueError as exc:
        raise ApiError(422, "VALIDATION_ERROR", "請求格式不正確") from exc
    req = ai_stock.validate(body)

    snap = await asyncio.to_thread(snapshots.latest)  # 可能讀檔，放到執行緒做，不卡住 event loop
    row = snap.rows.get(req["symbol"])
    if row is None:
        raise ApiError(404, "NOT_FOUND", "查無此股票")

    guard = _guard(request)
    ip = client_ip(request)
    key = ai_stock.cache_key(req, snap.date)
    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    request_id = get_request_id() or ""

    # 命中同題快取：不扣次數（追問不快取）
    if not req["followUp"]:
        cached = guard.cached(key)
        if cached is not None:

            async def replay():
                meta = {"requestId": request_id, "cached": True, "remainingToday": guard.remaining(ip)}
                yield ai_stock.sse("meta", meta)
                yield ai_stock.sse("delta", {"text": cached})
                yield ai_stock.sse("done", {})

            return StreamingResponse(replay(), media_type="text/event-stream", headers=headers)

    # 先扣次數：超過限流在開始串流之前就回 429，也不會為被擋下的請求花富果配額抓 K 線
    remaining = guard.consume(ip)
    try:
        holidays = await asyncio.to_thread(lambda: snapshots.holidays)  # 可能讀檔，不卡住 event loop
        status = market_status(now_taipei(), holidays)
        prompt = await ai_stock.build_prompt(req, snap, row, request.app.state.candles, status == "open")
    except Exception:
        guard.refund(ip)
        raise

    meta = {"requestId": request_id, "cached": False, "remainingToday": remaining}

    def on_success(text: str) -> None:
        if not req["followUp"]:
            guard.store(key, text)

    def on_failure(text: str) -> None:
        if not text:  # 沒有產生任何內容就失敗：退回次數
            guard.refund(ip)

    events = ai_stock.answer_events(request.app.state.ai_stream, prompt, meta, on_success, on_failure)
    return StreamingResponse(events, media_type="text/event-stream", headers=headers)


@router.post("/screener-from-text")
async def screener_from_text(request: Request, snapshots: Snapshots) -> dict[str, Any]:
    """自然語言轉篩選條件（M7）。存取控制和限流同 /api/ai/stock。"""
    settings = get_settings()
    check_origin(request, settings.public_origin)
    generate = request.app.state.ai_generate
    if generate is None:
        raise ApiError(503, "SERVICE_UNAVAILABLE", "AI 解讀尚未設定，請稍後再試")
    try:
        body = await request.json()
    except ValueError as exc:
        raise ApiError(422, "VALIDATION_ERROR", "請求格式不正確") from exc
    text = ai_screener.validate_text(body)

    snap = await asyncio.to_thread(snapshots.latest)  # 可能讀檔，放到執行緒做，不卡住 event loop
    industries = {
        r["industry"]: r["industry_name"]
        for r in snap.rows.values()
        if not r["is_etf"] and r.get("industry") and r.get("industry_name")
    }
    guard = _guard(request)
    ip = client_ip(request)
    remaining = guard.consume(ip)
    try:
        result = await ai_screener.convert(generate, text, industries)
    except ApiError as exc:
        if exc.status_code >= 500:  # 上游失敗：退回次數；模型有回應但條件不合法則照算
            guard.refund(ip)
        raise
    return {**result, "remainingToday": remaining}
