"""鉅亨網台股新聞（非官方 API，SPEC §5.3）。以這個模組隔離，之後要換來源只改這裡。"""

import time
from datetime import date, datetime, timedelta
from typing import Any

import httpx2 as httpx

from app.core.timeutil import TAIPEI
from app.market.sources.http import get_json

URL = "https://api.cnyes.com/media/api/v1/newslist/category/tw_stock"
PAGE_SIZE = 30
MAX_PAGES = 20
PAGE_DELAY_SECONDS = 1.0


def fetch_day(client: httpx.Client, day: date, *, delay: float = PAGE_DELAY_SECONDS) -> list[dict[str, Any]]:
    """抓取某一天（Asia/Taipei）的全部新聞，回傳原始 item。"""
    start = datetime.combine(day, datetime.min.time(), TAIPEI)
    end = start + timedelta(days=1) - timedelta(seconds=1)
    items: list[dict[str, Any]] = []
    page = 1
    while page <= MAX_PAGES:
        body = get_json(
            client,
            URL,
            params={
                "limit": PAGE_SIZE,
                "page": page,
                "startAt": int(start.timestamp()),
                "endAt": int(end.timestamp()),
            },
        )
        block = (body or {}).get("items") or {}
        items.extend(block.get("data") or [])
        last_page = int(block.get("last_page") or 1)
        if page >= last_page:
            break
        page += 1
        time.sleep(delay)
    return items


def to_news(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """原始 item → `{newsId, title, publishAt, stocks[]}`，依 newsId 去重、新到舊。"""
    seen: dict[int, dict[str, Any]] = {}
    for it in items:
        news_id = it.get("newsId")
        if news_id is None or news_id in seen:
            continue
        stocks = [str(s).strip() for s in (it.get("stock") or []) if str(s).strip()]
        seen[news_id] = {
            "newsId": int(news_id),
            "title": str(it.get("title") or "").strip(),
            "publishAt": int(it.get("publishAt") or 0),
            "stocks": stocks,
        }
    return sorted(seen.values(), key=lambda n: (n["publishAt"], n["newsId"]), reverse=True)


def news_url(news_id: int) -> str:
    return f"https://news.cnyes.com/news/id/{news_id}"
