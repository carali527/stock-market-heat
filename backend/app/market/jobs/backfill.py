"""Cloud Run Job「backfill」（SPEC §7.1）：上線前手動執行一次。

    python -m app.market.jobs.backfill [--snapshots 60] [--news-days 30] [--limit N]

1. 用交易所日成交和公司資料決定股票範圍（含 ETF）。
2. 每檔呼叫一次富果日 K（區間 364 天），每 1.1 秒最多 1 次。結果和 checkpoint 存在 Store，中斷後接著跑。
3. 回補 30 天鉅亨新聞。
4. 轉成 `daily/{date}`。已經由 daily Job 產生的日期不覆蓋（交易所資料為準）。
5. 為最近 N 個交易日建立快照，讓「查看歷史日期」從第一天就能用。
"""

import argparse
import json
import logging
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import httpx2 as httpx

from app.core.config import Settings, get_settings
from app.core.timeutil import now_taipei
from app.market import normalize as nz
from app.market.snapshots import build_and_publish, daily_dates, daily_path, news_path, raw_path, snapshot_path
from app.market.sources import cnyes, exchange, fugle
from app.market.sources.http import make_client
from app.market.store import Store, get_store, read_json, write_json

log = logging.getLogger("backfill")

CHECKPOINT = "backfill/checkpoint.json"
CHECKPOINT_EVERY = 20
MAX_CONSECUTIVE_FAILURES = 5


def candles_path(symbol: str) -> str:
    return f"backfill/candles/{symbol}.json.gz"


def universe(raw: dict[str, list[dict[str, Any]]]) -> tuple[date, dict[str, dict[str, Any]]]:
    day = nz.data_date(raw["twse_day"])
    rows = {**nz.parse_twse_day(raw["twse_day"]), **nz.parse_tpex_day(raw["tpex_day"])}
    industries = {**nz.parse_twse_company(raw.get("twse_co", [])), **nz.parse_tpex_company(raw.get("tpex_co", []))}
    out = {}
    for code, r in rows.items():
        out[code] = {
            "symbol": code,
            "name": r["name"],
            "market": r["market"],
            "is_etf": r["is_etf"],
            "industry": "00" if r["is_etf"] else industries.get(code),
            "exchange_volume": r["volume"],
        }
    return day, out


def volume_factor(candles: list[dict[str, Any]], day: date, exchange_volume: int | None) -> int:
    """富果日 K 的成交量單位和交易所（股數）比對：一致回傳 1，若是張數回傳 1000。"""
    match = next((c for c in candles if c.get("date") == day.isoformat()), None)
    if not match or not exchange_volume or not match.get("volume"):
        return 1
    ratio = exchange_volume / match["volume"]
    return 1000 if 900 <= ratio <= 1100 else 1


def candles_to_rows(
    candles_by_symbol: dict[str, list[dict[str, Any]]],
    info: dict[str, dict[str, Any]],
    factor: int,
) -> dict[str, list[dict[str, Any]]]:
    """富果日 K → 每天的日資料列（估值、營收留空；新聞數之後再填）。"""
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for symbol, candles in candles_by_symbol.items():
        meta = info[symbol]
        prev_close = None
        for c in sorted(candles, key=lambda c: c["date"]):
            close = c.get("close")
            change = c.get("change")
            if change is None and close is not None and prev_close is not None:
                change = round(close - prev_close, 4)
            volume = c.get("volume")
            by_day[c["date"]].append(
                {
                    "symbol": symbol,
                    "name": meta["name"],
                    "market": meta["market"],
                    "is_etf": meta["is_etf"],
                    "open": c.get("open"),
                    "high": c.get("high"),
                    "low": c.get("low"),
                    "close": close,
                    "change": change,
                    "volume": None if volume is None else int(volume * factor),
                    "value": c.get("turnover"),
                    "change_pct": nz.change_pct(close, change),
                    "industry": meta["industry"],
                    "pe": None,
                    "dividend_yield": None,
                    "pb": None,
                    "revenue_yoy_pct": None,
                    "revenue_month": None,
                    "news_count": 0,
                    "announcement_count": 0,
                }
            )
            prev_close = close
    return by_day


def run_backfill(
    store: Store,
    *,
    client: httpx.Client,
    settings: Settings,
    snapshots: int = 60,
    news_days: int = 30,
    limit: int | None = None,
    pacer: fugle.Pacer | None = None,
    fetch_news: Callable[[httpx.Client, date], list[dict[str, Any]]] = cnyes.fetch_day,
    fetch_candles: Callable[..., list[dict[str, Any]]] = fugle.fetch_daily_candles,
) -> dict[str, Any]:
    if not settings.fugle_api_key:
        raise SystemExit("缺少 FUGLE_API_KEY，無法回補")
    started = time.monotonic()
    pacer = pacer or fugle.Pacer(1.1)

    raw = {s: exchange.fetch(client, s) for s in ("twse_day", "tpex_day", "twse_co", "tpex_co")}
    end, info = universe(raw)
    start = end - timedelta(days=fugle.MAX_RANGE_DAYS)
    symbols = sorted(info)[:limit] if limit else sorted(info)

    checkpoint = read_json(store, CHECKPOINT) or {}
    if checkpoint.get("end") != end.isoformat():
        checkpoint = {"end": end.isoformat(), "done": [], "failed": []}
    done = set(checkpoint["done"])

    consecutive_failures = 0
    for i, symbol in enumerate(s for s in symbols if s not in done):
        pacer.wait()
        try:
            candles = fetch_candles(client, settings.fugle_api_key, symbol, start, end)
        except Exception as exc:
            log.warning("candles %s failed: %s", symbol, exc)
            checkpoint["failed"] = sorted(set(checkpoint["failed"]) | {symbol})
            consecutive_failures += 1
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                write_json(store, CHECKPOINT, checkpoint)
                raise SystemExit(f"富果連續 {consecutive_failures} 次失敗，停止回補（可能是金鑰或配額問題）：{exc}")
            continue
        consecutive_failures = 0
        write_json(store, candles_path(symbol), candles)
        done.add(symbol)
        checkpoint["failed"] = [s for s in checkpoint["failed"] if s != symbol]
        if (i + 1) % CHECKPOINT_EVERY == 0:
            checkpoint["done"] = sorted(done)
            write_json(store, CHECKPOINT, checkpoint)
            log.info("backfill progress %d/%d", len(done), len(symbols))
    checkpoint["done"] = sorted(done)
    write_json(store, CHECKPOINT, checkpoint)

    # 新聞
    for offset in range(news_days):
        day = end - timedelta(days=offset)
        if store.exists(news_path(day.isoformat())):
            continue
        try:
            items = fetch_news(client, day)
        except Exception as exc:
            log.warning("news %s failed: %s", day, exc)
            continue
        write_json(store, raw_path("cnyes", day.isoformat()), items)
        write_json(store, news_path(day.isoformat()), cnyes.to_news(items))

    # 轉成日資料
    candles_by_symbol = {s: read_json(store, candles_path(s)) or [] for s in sorted(done) if s in info}
    probe = next((s for s in ("2330", *sorted(candles_by_symbol)) if candles_by_symbol.get(s)), None)
    factor = volume_factor(candles_by_symbol.get(probe, []), end, info.get(probe, {}).get("exchange_volume")) if probe else 1
    existing = set(daily_dates(store))
    written = []
    for d, rows in sorted(candles_to_rows(candles_by_symbol, info, factor).items()):
        if d in existing:
            continue
        counts: dict[str, int] = defaultdict(int)
        for item in read_json(store, news_path(d)) or []:
            for s in set(item["stocks"]):
                counts[s] += 1
        for r in rows:
            r["news_count"] = counts.get(r["symbol"], 0)
        write_json(store, daily_path(d), sorted(rows, key=lambda r: r["symbol"]))
        written.append(d)

    # 最近 N 天的快照（不移動 latest，之後由 daily Job 接手）。
    # daily Job 已經產生的快照有指數和公告，回補沒有這些資料，不能覆蓋。
    built = []
    for d in daily_dates(store)[-snapshots:] if snapshots else []:
        if d in existing and store.exists(snapshot_path(d)):
            continue
        build_and_publish(
            store,
            d,
            weights=settings.attention_weights,
            news_ok=store.exists(news_path(d)),
            indices=[],
            announcements=[],
            recent_announcements=[],
            stale_sources=["backfill"],
            make_latest=False,
        )
        built.append(d)

    return {
        "stage": "backfill_job",
        "end": end.isoformat(),
        "symbols": len(symbols),
        "done": len(done),
        "failed": checkpoint["failed"],
        "volumeFactor": factor,
        "dailyWritten": len(written),
        "snapshotsBuilt": len(built),
        "elapsedSeconds": round(time.monotonic() - started, 1),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="一次性回補 Job")
    parser.add_argument("--snapshots", type=int, default=60, help="為最近幾個交易日建立快照")
    parser.add_argument("--news-days", type=int, default=30)
    parser.add_argument("--limit", type=int, default=None, help="只回補前 N 檔（測試用）")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    from dotenv import load_dotenv

    from app.core.config import BACKEND_DIR

    load_dotenv(BACKEND_DIR / ".env")
    settings = get_settings()
    log.info("backfill start %s", now_taipei().isoformat(timespec="seconds"))
    with make_client() as client:
        summary = run_backfill(
            get_store(settings),
            client=client,
            settings=settings,
            snapshots=args.snapshots,
            news_days=args.news_days,
            limit=args.limit,
        )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
