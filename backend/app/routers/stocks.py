"""股票 API（SPEC §8.1）：搜尋清單、自選股批次查詢、個股詳細、新聞、公告、K 線。"""

import asyncio
import math
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, Response

from app.core.errors import ApiError
from app.core.timeutil import market_status, now_taipei
from app.routers.market import Snapshots
from app.services import views
from app.services.ai_guard import client_ip
from app.services.announcements import find_announcement
from app.services.fugle_rest import CandleService, IpBudget, default_range
from app.services.snapshots import Snapshot, SnapshotService

router = APIRouter(prefix="/api/stocks")

MAX_BATCH = 50
NEWS_LIST_SIZE = 10
ANNOUNCEMENT_CALLS_PER_MINUTE = 20  # 每個 IP；查無的 ID 也會讀 GCS，所以要限制（SPEC §8.1、§15.22）
_announcement_budget = IpBudget(ANNOUNCEMENT_CALLS_PER_MINUTE)


@router.get("")
def stocks(snapshots: Snapshots, response: Response, symbols: str | None = None) -> Any:
    snap = snapshots.latest()
    if symbols is None:
        response.headers["Cache-Control"] = "public, max-age=3600"
        return [views.search_item(r) for r in sorted(snap.rows.values(), key=lambda r: r["symbol"])]

    wanted = list(dict.fromkeys(s.strip().upper() for s in symbols.split(",") if s.strip()))
    if len(wanted) > MAX_BATCH:
        raise ApiError(422, "VALIDATION_ERROR", f"一次最多查詢 {MAX_BATCH} 檔")
    return {
        "asOf": snap.date,
        "items": [views.stock_row_with_presets(snap.rows[s]) for s in wanted if s in snap.rows],
        "notFound": [s for s in wanted if s not in snap.rows],
    }


@router.get("/{symbol}")
async def stock(symbol: str, request: Request, snapshots: Snapshots) -> dict[str, Any]:
    snap = await asyncio.to_thread(snapshots.latest)  # 可能讀檔，放到執行緒做，不卡住 event loop
    row = snap.rows.get(symbol.upper())
    if row is None:
        raise ApiError(404, "NOT_FOUND", "查無此股票")
    now = now_taipei()
    # 盤後才查當天收盤（SPEC §3.5）；盤前、盤中、休市時頁首沿用快照的收盤與資料日期
    quote = None
    holidays = await asyncio.to_thread(lambda: snapshots.holidays)  # 可能讀檔，不卡住 event loop
    if market_status(now, holidays) == "after_close":
        candles: CandleService = request.app.state.candles
        quote = await candles.daily_quote(row["symbol"], now.date())
    return {
        "asOf": snap.date,
        **views.stock_detail(
            row,
            snap.news[:NEWS_LIST_SIZE],
            snap.announcements_by_symbol.get(row["symbol"], []),
        ),
        "quote": quote,
    }


def _row(snapshots: SnapshotService, symbol: str) -> tuple[Snapshot, dict[str, Any]]:
    snap = snapshots.latest()
    row = snap.rows.get(symbol.upper())
    if row is None:
        raise ApiError(404, "NOT_FOUND", "查無此股票")
    return snap, row


@router.get("/{symbol}/announcements/{ann_id}")
def announcement(symbol: str, ann_id: str, request: Request, snapshots: Snapshots) -> dict[str, Any]:
    """公告詳細內容，從 raw 重大訊息讀出（SPEC §8.0、§8.1）。"""
    wait = _announcement_budget.try_take(client_ip(request), 1)
    if wait:
        raise ApiError(429, "RATE_LIMITED", "公告查詢太頻繁，請稍後再試", {"Retry-After": str(math.ceil(wait))})
    found = find_announcement(snapshots.store, symbol.upper(), ann_id)
    if found is None:
        raise ApiError(404, "NOT_FOUND", "查無此公告")
    return {
        **views.announcement(found),
        "description": found["description"],
        "clause": found["clause"],
        "occurredDate": found["occurredDate"],
    }


@router.get("/{symbol}/candles")
async def candles(
    symbol: str,
    request: Request,
    snapshots: Snapshots,
    tf: Annotated[Literal["D", "W", "M", "1", "5", "15", "30", "60"], Query()] = "D",
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
) -> dict[str, Any]:
    snap, row = await asyncio.to_thread(_row, snapshots, symbol)
    now = now_taipei()
    holidays = await asyncio.to_thread(lambda: snapshots.holidays)  # 可能讀檔，不卡住 event loop
    status = market_status(now, holidays)
    # 分 K「當日」：今天有交易就是今天，否則用最新快照的日期
    latest = now.date() if status in ("open", "after_close") else date.fromisoformat(snap.date)
    d_start, d_end = default_range(tf, latest)
    start, end = start or d_start, end or d_end
    if start > end:
        raise ApiError(422, "VALIDATION_ERROR", "開始日期不能晚於結束日期")
    service: CandleService = request.app.state.candles
    rows = await service.candles(
        row["symbol"],
        tf,
        start,
        end,
        snapshot_date=snap.date,
        market_open=status == "open",
        today=now.date(),
        ip=client_ip(request),
    )
    return {"symbol": row["symbol"], "tf": tf, "from": start.isoformat(), "to": end.isoformat(), "candles": rows}
