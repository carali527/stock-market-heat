"""市場 API（SPEC §8.1）：日期清單、熱度首頁 overview、產業個股。"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request

from app.core.errors import ApiError
from app.core.timeutil import market_status, now_taipei
from app.services import views
from app.services.snapshots import Snapshot, SnapshotService

router = APIRouter(prefix="/api/market")

NEWS_LIST_SIZE = 10

DateParam = Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")]


def get_snapshots(request: Request) -> SnapshotService:
    return request.app.state.snapshots


Snapshots = Annotated[SnapshotService, Depends(get_snapshots)]


def _rows(snap: Snapshot, symbols: list[str]) -> list[dict[str, Any]]:
    return [views.stock_row(snap.rows[s]) for s in symbols if s in snap.rows]


def _ai_summary(snap: Snapshot) -> dict[str, Any]:
    ai = snap.ai
    if not ai:
        return {"status": "pending"}
    if ai.get("status") == "ready":
        return {"status": "ready", "sections": ai["sections"]}
    return {"status": "failed"}


@router.get("/dates")
def dates(snapshots: Snapshots) -> dict[str, Any]:
    latest = snapshots.latest()
    return {"latest": latest.date, "dates": snapshots.dates()}


@router.get("/overview")
def overview(snapshots: Snapshots, date: DateParam = None) -> dict[str, Any]:
    snap = snapshots.get(date)
    data = snap.data
    return {
        "asOf": snap.date,
        "isLatest": snap.date == snapshots.latest_date(),
        "marketStatus": market_status(now_taipei(), snapshots.holidays),
        "indices": [{k: i[k] for k in ("code", "name", "close", "change", "changePct")} for i in data["indices"]],
        "breadth": data["breadth"],
        "totalValue": data["totalValue"],
        "totalValueVs5dPct": data["totalValueVs5dPct"],
        "industries": [
            {
                **{
                    k: i[k]
                    for k in ("code", "name", "changePct", "changePctValueWeighted", "valueShare", "valueVs5d", "upRatio")
                },
                "topStocks": _rows(snap, i["topSymbols"]),
            }
            for i in data["industries"]
        ],
        "attentionTop": _rows(snap, data["attentionTop"]),
        "rankings": {key: _rows(snap, symbols) for key, symbols in data["rankings"].items()},
        "announcements": {
            "total": len(data["announcements"]),
            "items": [views.announcement(a) for a in data["announcements"]],
        },
        "news": [views.news_item(n) for n in snap.news[:NEWS_LIST_SIZE]],
        "aiSummary": _ai_summary(snap),
        "degraded": {"news": data["newsDegraded"], "staleSources": data["staleSources"]},
    }


@router.get("/industries/{code}")
def industry(code: str, snapshots: Snapshots, date: DateParam = None) -> dict[str, Any]:
    snap = snapshots.get(date)
    info = next((i for i in snap.data["industries"] if i["code"] == code), None)
    if info is None:
        raise ApiError(404, "NOT_FOUND", "查無此產業")
    rows = [r for r in snap.rows.values() if r.get("industry") == code and not r["is_etf"]]
    rows.sort(key=lambda r: (r.get("change_pct") is None, -(r.get("change_pct") or 0)))
    return {
        "asOf": snap.date,
        "industry": {k: info[k] for k in ("code", "name", "changePct", "valueShare", "upRatio")},
        "items": [views.stock_row(r) for r in rows],
    }
