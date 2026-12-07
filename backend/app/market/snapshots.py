"""Store 中的檔案配置（SPEC §7.2）與 Job 共用的讀寫函式。"""

from datetime import datetime
from typing import Any

from app.core.timeutil import TAIPEI
from app.market.builder import build_snapshot
from app.market.store import Store, read_json, write_json

HISTORY_DAYS = 260
NEWS_DAYS = 30
ANNOUNCEMENT_DAYS = 30
MAX_NEWS_RECENT = 300


def raw_path(source: str, day: str) -> str:
    return f"raw/{source}/{day}.json.gz"


def daily_path(day: str) -> str:
    return f"daily/{day}.json.gz"


def news_path(day: str) -> str:
    return f"news/{day}.json.gz"


def snapshot_path(day: str) -> str:
    return f"snapshot/{day}.json.gz"


def ai_daily_path(day: str) -> str:
    return f"ai/market-daily/{day}.json"


HOLIDAYS = "meta/holidays.json"
LATEST = "snapshot/latest.json"
INDEX = "snapshot/index.json"


def _dates(store: Store, prefix: str) -> list[str]:
    out = []
    for path in store.list(prefix):
        name = path.rsplit("/", 1)[-1]
        if name.endswith(".json.gz"):
            out.append(name.removesuffix(".json.gz"))
    return sorted(out)


def daily_dates(store: Store) -> list[str]:
    return _dates(store, "daily")


def load_history(store: Store, day: str, days: int = HISTORY_DAYS) -> list[list[dict[str, Any]]]:
    dates = [d for d in daily_dates(store) if d <= day][-days:]
    return [read_json(store, daily_path(d)) or [] for d in dates]


def load_recent_news(store: Store, day: str) -> list[dict[str, Any]]:
    dates = [d for d in _dates(store, "news") if d <= day][-NEWS_DAYS:]
    items: dict[str, dict[str, Any]] = {}
    for d in dates:
        for item in read_json(store, news_path(d)) or []:
            if "url" not in item:  # 舊的鉅亨格式（ADR 0016 之前），不再顯示
                continue
            items[str(item["newsId"])] = item
    return sorted(items.values(), key=lambda n: (n["publishAt"], n["newsId"]), reverse=True)[:MAX_NEWS_RECENT]


def load_recent_announcements(store: Store, day: str, parsers: dict[str, Any]) -> list[dict[str, Any]]:
    """從 raw 重大訊息讀出最近 30 個交易日的公告，依 id 去重、新到舊。"""
    dates = [d for d in daily_dates(store) if d <= day][-ANNOUNCEMENT_DAYS:]
    items: dict[str, dict[str, Any]] = {}
    for d in dates:
        for source, parse in parsers.items():
            raw = read_json(store, raw_path(source, d))
            if raw:
                for a in parse(raw):
                    if a["date"] <= day:  # 舊的 raw 檔可能混入晚於快照日期的公告，以公告本身的日期為準
                        items[a["id"]] = a
    return sorted(items.values(), key=lambda a: (a["date"], a["time"], a["id"]), reverse=True)


def publish_snapshot(store: Store, snapshot: dict[str, Any], *, make_latest: bool = True) -> None:
    """寫入快照並更新 index.json；make_latest 時更新 latest.json（只會往後移，不會倒退）。"""
    day = snapshot["date"]
    path = snapshot_path(day)
    write_json(store, path, snapshot)

    index = read_json(store, INDEX) or {"dates": []}
    dates = sorted(set(index["dates"]) | {day}, reverse=True)
    write_json(store, INDEX, {"dates": dates})

    latest = read_json(store, LATEST)
    if make_latest and (latest is None or latest["date"] <= day):
        write_json(
            store,
            LATEST,
            {"date": day, "path": path, "builtAt": snapshot.get("builtAt") or datetime.now(TAIPEI).isoformat()},
        )


def build_and_publish(
    store: Store,
    day: str,
    *,
    weights: tuple[float, float],
    news_ok: bool,
    indices: list[dict[str, Any]],
    announcements: list[dict[str, Any]],
    recent_announcements: list[dict[str, Any]],
    stale_sources: list[str],
    make_latest: bool = True,
) -> dict[str, Any]:
    history = load_history(store, day)
    if not history:
        raise ValueError(f"找不到 {day} 的日資料")
    snapshot = build_snapshot(
        day,
        history,
        weights=weights,
        news_ok=news_ok,
        news=load_recent_news(store, day),
        indices=indices,
        announcements=announcements,
        recent_announcements=recent_announcements,
        stale_sources=stale_sources,
    )
    publish_snapshot(store, snapshot, make_latest=make_latest)
    return snapshot
