"""快照列 → API 回應格式（SPEC §8.0）。所有列表都用同一個 `StockRow`。"""

from datetime import datetime
from typing import Any

from app.core.timeutil import TAIPEI
from app.market.indicators import attention_level
from app.market.sources.cnyes import news_url


def _r(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


def _published_at(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, TAIPEI).isoformat(timespec="seconds")


def stock_row(row: dict[str, Any]) -> dict[str, Any]:
    parts = row.get("attention_parts")
    news = row.get("latest_news")
    return {
        "symbol": row["symbol"],
        "name": row["name"],
        "market": row["market"],
        "industry": row.get("industry"),
        "industryName": row.get("industry_name"),
        "isEtf": row["is_etf"],
        "close": row.get("close"),
        "change": _r(row.get("change")),
        "changePct": row.get("change_pct"),
        "volume": row.get("volume"),
        "value": row.get("value"),
        "volumeRatio5d": row.get("volume_ratio_5d"),
        "attention": _r(row.get("attention")),
        "attentionRank": row.get("attention_rank"),
        "attentionParts": {k: _r(v) for k, v in parts.items()} if parts else None,
        "latestNews": {
            "title": news["title"],
            "url": news_url(news["newsId"]),
            "publishedAt": _published_at(news["publishAt"]),
        }
        if news
        else None,
    }


def stock_row_with_presets(row: dict[str, Any]) -> dict[str, Any]:
    return {**stock_row(row), "matchedPresets": list(row.get("matched_presets") or [])}


def news_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "newsId": item["newsId"],
        "title": item["title"],
        "url": news_url(item["newsId"]),
        "publishedAt": _published_at(item["publishAt"]),
        "symbols": item["stocks"],
    }


def announcement(a: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": a["id"],
        "symbol": a["symbol"],
        "name": a["name"],
        "date": a["date"],
        "time": a["time"],
        "subject": a["subject"],
        "path": f"/stocks/{a['symbol']}/announcements/{a['id']}",
    }


def stock_detail(row: dict[str, Any], news: list[dict[str, Any]], announcements: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        **stock_row_with_presets(row),
        "open": row.get("open"),
        "high": row.get("high"),
        "low": row.get("low"),
        "ma5": row.get("ma5"),
        "ma20": row.get("ma20"),
        "ma60": row.get("ma60"),
        "ma20GapPct": row.get("ma20_gap_pct"),
        "ma60GapPct": row.get("ma60_gap_pct"),
        "rsi14": row.get("rsi14"),
        "high52w": row.get("high_52w"),
        "low52w": row.get("low_52w"),
        "pe": row.get("pe"),
        "dividendYield": row.get("dividend_yield"),
        "pb": row.get("pb"),
        "revenueYoyPct": row.get("revenue_yoy_pct"),
        "revenueMonth": row.get("revenue_month"),
        "attentionLevel": None if row["is_etf"] else attention_level(row.get("attention")),
        "news": [news_item(n) for n in news[:10]],
        "announcements": [announcement(a) for a in announcements[:5]],
    }


def search_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "symbol": row["symbol"],
        "name": row["name"],
        "market": row["market"],
        "industry": row.get("industry"),
        "industryName": row.get("industry_name"),
        "isEtf": row["is_etf"],
    }
