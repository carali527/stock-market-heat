"""選股器 API（SPEC §8.2）。只查最新一天的快照。"""

import asyncio
from typing import Any

from fastapi import APIRouter, Request

from app.core.errors import ApiError
from app.routers.market import Snapshots
from app.services import screener, views

router = APIRouter(prefix="/api/screener")


@router.get("/fields")
def fields() -> dict[str, Any]:
    return screener.fields_payload()


@router.post("")
async def run(request: Request, snapshots: Snapshots) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError as exc:
        raise ApiError(422, "VALIDATION_ERROR", "篩選條件格式不正確") from exc
    query = screener.validate(body)
    snap = await asyncio.to_thread(snapshots.latest)  # 可能讀檔，放到執行緒做，不卡住 event loop
    total, rows = screener.run(list(snap.rows.values()), query)
    return {
        "asOf": snap.date,
        "total": total,
        "items": [{**views.stock_row_with_presets(r), "metrics": screener.metrics(r)} for r in rows],
    }
