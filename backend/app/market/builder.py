"""由日資料歷史組成 API 使用的完整快照（SPEC §7.1 第 5 步、§7.4）。純函式，不碰 Store。"""

from collections import defaultdict
from datetime import datetime
from statistics import fmean
from typing import Any

from app.core.timeutil import TAIPEI
from app.market import indicators as ind
from app.market.industries import industry_name
from app.market.presets import matched_presets

RANKING_SIZE = 30
TOP_STOCKS_PER_INDUSTRY = 3


def _r(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


def _stock_series(history: list[list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    """依股票整理成由舊到新、只含有收盤價的列。"""
    series: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rows in history:
        for row in rows:
            if row.get("close") is not None:
                series[row["symbol"]].append(row)
    return series


def compute_row(
    today: dict[str, Any],
    past: list[dict[str, Any]],
    weights: tuple[float, float, float],
    news_ok: bool,
) -> dict[str, Any]:
    """past：該股票由舊到新、含今日的交易列。"""
    row = dict(today)
    row["industry_name"] = industry_name(row.get("industry"))
    closes =[r["close"] for r in past]
    highs = [r["high"] if r.get("high") is not None else r["close"] for r in past]
    lows = [r["low"] if r.get("low") is not None else r["close"] for r in past]
    volumes = [float(r.get("volume") or 0) for r in past]

    traded = today.get("close") is not None
    ma5, ma20, ma60 = (ind.sma(closes, n) if traded else None for n in (5, 20, 60))
    high_52w, low_52w = ind.high_low(highs, lows) if traded else (None, None)
    row.update(
        ma5=_r(ma5),
        ma20=_r(ma20),
        ma60=_r(ma60),
        ma20_gap_pct=_r(ind.gap_pct(today.get("close"), ma20)),
        ma60_gap_pct=_r(ind.gap_pct(today.get("close"), ma60)),
        volume_ratio_5d=_r(ind.volume_ratio_5d(volumes)) if traded else None,
        rsi14=_r(ind.rsi(closes)) if traded else None,
        high_52w=high_52w,
        low_52w=low_52w,
        cross_above_ma20=traded and ind.cross_above(closes, 20),
        cross_above_ma60=traded and ind.cross_above(closes, 60),
        is_new_high_52w=traded and high_52w is not None and today["close"] >= high_52w,
    )

    parts = None
    if traded and not today["is_etf"]:
        parts = ind.attention_parts(
            [float(r.get("news_count") or 0) for r in past],
            volumes,
            [abs(r.get("change_pct") or 0.0) for r in past],
            weights,
            news_ok=news_ok,
        )
    row["attention"] = _r(parts["attention"], 4) if parts else None
    row["attention_parts"] = (
        {"news": parts["news"], "volume": parts["volume"], "move": parts["move"]} if parts else None
    )
    row["attention_z"] = (
        {"news": parts["z_news"], "volume": parts["z_volume"], "move": parts["z_move"]} if parts else None
    )
    row["attention_rank"] = None
    return row


def _industries(
    stocks: list[dict[str, Any]], history: list[list[dict[str, Any]]], total_value: float
) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in stocks:
        if row.get("industry"):
            groups[row["industry"]].append(row)

    past_values: dict[str, list[float]] = defaultdict(list)
    for rows in history[-6:-1]:
        per_day: dict[str, float] = defaultdict(float)
        for r in rows:
            if not r.get("is_etf") and r.get("industry") and r.get("value"):
                per_day[r["industry"]] += r["value"]
        for code, value in per_day.items():
            past_values[code].append(value)

    out = []
    for code, rows in groups.items():
        value = float(sum(r.get("value") or 0 for r in rows))
        pcts = [r["change_pct"] for r in rows if r.get("change_pct") is not None]
        weighted = [(r["change_pct"], r.get("value") or 0) for r in rows if r.get("change_pct") is not None]
        weight_sum = sum(w for _, w in weighted)
        prev = past_values.get(code, [])
        top = sorted((r for r in rows if r.get("change_pct") is not None), key=lambda r: -r["change_pct"])
        out.append(
            {
                "code": code,
                "name": industry_name(code),
                "count": len(rows),
                "changePct": _r(fmean(pcts)) if pcts else None,
                "changePctValueWeighted": _r(sum(p * w for p, w in weighted) / weight_sum) if weight_sum else None,
                "value": value,
                "valueShare": _r(value / total_value * 100) if total_value else None,
                "valueVs5d": _r(value / fmean(prev)) if prev and fmean(prev) else None,
                "upRatio": _r(sum(1 for p in pcts if p > 0) / len(pcts), 4) if pcts else None,
                "topSymbols": [r["symbol"] for r in top[:TOP_STOCKS_PER_INDUSTRY]],
            }
        )
    out.sort(key=lambda i: -i["value"])
    return out


def _ranking(rows: list[dict[str, Any]], key: str, reverse: bool = True) -> list[str]:
    """依 key 排序（同分時成交值大的在前），取前 30 檔代碼。"""
    sign = -1 if reverse else 1
    usable = [r for r in rows if r.get(key) is not None]
    usable.sort(key=lambda r: (sign * r[key], -(r.get("value") or 0)))
    return [r["symbol"] for r in usable[:RANKING_SIZE]]


def build_snapshot(
    date: str,
    history: list[list[dict[str, Any]]],
    *,
    weights: tuple[float, float, float],
    news_ok: bool,
    news_today: list[dict[str, Any]],
    news_recent: list[dict[str, Any]],
    indices: list[dict[str, Any]],
    announcements: list[dict[str, Any]],
    recent_announcements: list[dict[str, Any]],
    stale_sources: list[str],
    built_at: datetime | None = None,
) -> dict[str, Any]:
    """history：由舊到新的日資料，最後一個是 date 當天。"""
    today_rows = history[-1]
    series = _stock_series(history)

    latest_news: dict[str, dict[str, Any]] = {}
    for item in news_today:  # 新到舊
        for symbol in item["stocks"]:
            latest_news.setdefault(symbol, item)

    rows = []
    for today in today_rows:
        row = compute_row(today, series.get(today["symbol"], []), weights, news_ok)
        row["matched_presets"] = matched_presets(row)
        news = latest_news.get(row["symbol"])
        row["latest_news"] = (
            {"newsId": news["newsId"], "title": news["title"], "publishAt": news["publishAt"]} if news else None
        )
        rows.append(row)

    stocks = [r for r in rows if not r["is_etf"] and r.get("close") is not None]
    etfs = [r for r in rows if r["is_etf"] and r.get("close") is not None]

    ranked = sorted((r for r in stocks if r["attention"] is not None), key=lambda r: -r["attention"])
    for i, r in enumerate(ranked, start=1):
        r["attention_rank"] = i

    total_value = float(sum(r.get("value") or 0 for r in rows))
    past_totals = [float(sum(r.get("value") or 0 for r in day)) for day in history[-6:-1]]
    stock_value = float(sum(r.get("value") or 0 for r in stocks))

    return {
        "date": date,
        "builtAt": (built_at or datetime.now(TAIPEI)).isoformat(timespec="seconds"),
        "newsDegraded": not news_ok,
        "attentionDegraded": not news_ok,
        "staleSources": sorted(stale_sources),
        "indices": indices,
        "breadth": {
            "up": sum(1 for r in stocks if (r.get("change_pct") or 0) > 0),
            "down": sum(1 for r in stocks if (r.get("change_pct") or 0) < 0),
            "flat": sum(1 for r in stocks if (r.get("change_pct") or 0) == 0),
        },
        "totalValue": total_value,
        "totalValueVs5dPct": _r((total_value / fmean(past_totals) - 1) * 100)
        if past_totals and fmean(past_totals)
        else None,
        "industries": _industries(stocks, history, stock_value),
        "attentionTop": [r["symbol"] for r in ranked[:RANKING_SIZE]],
        "rankings": {
            "gainers": _ranking(stocks, "change_pct"),
            "losers": _ranking(stocks, "change_pct", reverse=False),
            "value": _ranking(stocks, "value"),
            "volumeSurge": _ranking(stocks, "volume_ratio_5d"),
            "etf": _ranking(etfs, "value"),
        },
        "announcements": [_ann_summary(a) for a in announcements],
        "recentAnnouncements": [_ann_summary(a) for a in recent_announcements],
        "news": news_recent,
        "rows": rows,
    }


def _ann_summary(a: dict[str, Any]) -> dict[str, Any]:
    return {k: a[k] for k in ("id", "symbol", "name", "date", "time", "subject")}
