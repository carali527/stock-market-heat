"""Cloud Run Job「daily」（SPEC §7.1、§7.6）。

    python -m app.market.jobs.daily [--force] [--allow-past]

- 接受今天，或今天之前最近一個交易日的資料（證交所當天 21:00 還沒有當天資料，隔天 07:00 的檢查已經有，確切時間沒有量到；排程在 13–16 點每小時、18 點、21 點與隔天 07 點都會跑，見 SPEC §7.6）。
  更舊的資料、或前一個交易日已經有快照：直接結束（不算錯誤）。
- 已經處理過：直接結束；`--force` 強制重建。例外：快照已經存在、但市場解讀不是 ready（失敗或還沒產生），這次只重新產生解讀（`result` 為 `ai_retried`），不重建快照（§7.1）。
- 只有日成交失敗才算整個 Job 失敗；其他來源失敗時沿用前一期，並標記 stale_sources。
- `--allow-past`：本機開發用，接受交易所目前提供的最新一天（即使不是今天）。
"""

import argparse
import json
import logging
import sys
import time
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

import httpx2 as httpx

from app.core.config import Settings, get_settings
from app.core.timeutil import is_trading_day, now_taipei
from app.market import ai_daily
from app.market import normalize as nz
from app.market.snapshots import (
    HOLIDAYS,
    ai_daily_path,
    build_and_publish,
    daily_dates,
    daily_path,
    load_recent_announcements,
    news_path,
    raw_path,
    snapshot_path,
)
from app.market.sources import exchange, yahoo_rss
from app.market.sources.http import make_client
from app.market.store import Store, get_store, read_json, write_json

log = logging.getLogger("daily")

DAY_SOURCES = ("twse_day", "tpex_day")
ANNOUNCEMENT_PARSERS = {"twse_ann": nz.parse_twse_announcements, "tpex_ann": nz.parse_tpex_announcements}

NewsFetcher = Callable[[httpx.Client], list[dict[str, Any]]]


class JobFailed(Exception):
    pass


def _fetch_all(client: httpx.Client) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    results, failed = {}, []
    for source in exchange.SOURCES:
        try:
            results[source] = exchange.fetch(client, source)
        except Exception as exc:
            log.warning("source %s failed: %s", source, exc)
            failed.append(source)
    return results, failed


def _is_latest_before(day: date, today: date, holidays: set[str]) -> bool:
    """day 在 today 之前，而且兩者之間沒有其他交易日。"""
    if day >= today:
        return False
    return not any(
        is_trading_day(date.fromordinal(o), holidays) for o in range(day.toordinal() + 1, today.toordinal())
    )


def _per_symbol_counts(symbol_lists: list[list[str]]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for symbols in symbol_lists:
        counts.update(set(symbols))
    return dict(counts)


def _ai_needs_retry(store: Store, day: str) -> bool:
    """快照已經存在，而且市場解讀還不是 ready（還沒產生，或上次失敗）。"""
    if not store.exists(snapshot_path(day)):
        return False
    ai = read_json(store, ai_daily_path(day))
    return not ai or ai.get("status") != "ready"


def run_daily(
    store: Store,
    *,
    client: httpx.Client,
    settings: Settings,
    now: datetime | None = None,
    force: bool = False,
    allow_past: bool = False,
    fetch_news: NewsFetcher = yahoo_rss.fetch,
    generate: ai_daily.Generate | None = None,
) -> dict[str, Any]:
    started = time.monotonic()
    now = now or now_taipei()
    summary: dict[str, Any] = {"stage": "daily_job", "today": now.date().isoformat()}

    raw, failed = _fetch_all(client)
    if any(s in failed for s in DAY_SOURCES):
        raise JobFailed(f"日成交資料抓取失敗：{[s for s in DAY_SOURCES if s in failed]}")

    # 休市日：和既有清單合併
    holidays = read_json(store, HOLIDAYS) or []
    if "holidays" in raw:
        holidays = nz.merge_holidays(holidays, nz.parse_holidays(raw["holidays"]))
        write_json(store, HOLIDAYS, holidays)

    day = nz.data_date(raw["twse_day"])
    tpex_day = nz.data_date(raw["tpex_day"])
    summary["dataDate"] = day.isoformat()
    # 快照已經存在、市場解讀還沒成功（Gemini 失敗或輸出被擋）：只重新產生解讀，不重建快照（§7.1、§10.3）。
    # 放在上市、上櫃日期檢查之前：傍晚上櫃已更新、上市還沒時，這次排程也能補上。
    if generate is not None and not force and _ai_needs_retry(store, day.isoformat()):
        snapshot = read_json(store, snapshot_path(day.isoformat()))
        ai = ai_daily.generate_market_daily(snapshot, generate, settings.gemini_model)
        write_json(store, ai_daily_path(day.isoformat()), ai)
        return {
            **summary,
            "result": "ai_retried",
            "aiStatus": ai["status"],
            "elapsedSeconds": round(time.monotonic() - started, 1),
        }
    if tpex_day != day:
        return {**summary, "result": "not_ready", "reason": f"上櫃資料日期 {tpex_day} 和上市 {day} 不一致"}

    today = now.date()
    holiday_set = set(holidays)
    d = day.isoformat()
    # 證交所當天 21:00 還沒有當天資料（實測隔天 07:00 已有），所以也接受「今天之前最近一個交易日」的資料；更新較晚時由之後的排程補上（§7.6）
    if day != today and not allow_past:
        if not _is_latest_before(day, today, holiday_set):
            return {**summary, "result": "skipped", "reason": "交易所尚未更新"}
        if store.exists(snapshot_path(d)) and not force:
            reason = "休市" if not is_trading_day(today, holiday_set) else "交易所尚未更新"
            return {**summary, "result": "skipped", "reason": reason}

    if store.exists(snapshot_path(d)) and not force:
        return {**summary, "result": "already_done"}

    # 公告清單含有晚於資料日期的公告（補建較早的一天時，交易所已經是之後的公告）：這一天不採用、不覆寫，標為失效
    for source, parse in ANNOUNCEMENT_PARSERS.items():
        if source in raw and any(a["date"] > d for a in parse(raw[source])):
            log.warning("%s 含有晚於 %s 的公告，這一天不寫入", source, d)
            del raw[source]
            failed.append(source)

    # 原始回應
    for source, rows in raw.items():
        write_json(store, raw_path(source, d), rows)

    # 新聞列表（Yahoo股市 RSS，只顯示、不計分；SPEC §5.3）
    news_ok = True
    try:
        news = fetch_news(client)
        if not news:  # 解析後沒有任何新聞：當成來源失效，不要顯示成「沒有新聞」
            raise ValueError("RSS 沒有解析出任何新聞")
        write_json(store, raw_path("yahoo_rss", d), news)
        write_json(store, news_path(d), news)
    except Exception as exc:
        log.warning("news failed: %s", exc)
        news_ok, news = False, []
        failed.append("yahoo_rss")

    announcements = sorted(
        [a for source, parse in ANNOUNCEMENT_PARSERS.items() if source in raw for a in parse(raw[source])],
        key=lambda a: (a["date"], a["time"], a["id"]),
        reverse=True,
    )

    # 正規化
    if store.exists(daily_path(d)) and not force:
        rows = read_json(store, daily_path(d))
        summary["normalize"] = "skipped"
    else:
        prev_dates = [x for x in daily_dates(store) if x < d]
        previous = {r["symbol"]: r for r in (read_json(store, daily_path(prev_dates[-1])) if prev_dates else [])}

        ann_counts = _per_symbol_counts([[a["symbol"]] for a in announcements if a["date"] == d])
        rows = []
        # 上市、上櫃各自處理：某個市場的來源失敗時，只有該市場沿用前一期
        for market, parse_day, parse_val, parse_co in (
            ("twse", nz.parse_twse_day, nz.parse_twse_valuation, nz.parse_twse_company),
            ("tpex", nz.parse_tpex_day, nz.parse_tpex_valuation, nz.parse_tpex_company),
        ):
            rows += nz.build_daily_rows(
                parse_day(raw[f"{market}_day"]),
                valuation=parse_val(raw[f"{market}_val"]) if f"{market}_val" in raw else None,
                industries=parse_co(raw[f"{market}_co"]) if f"{market}_co" in raw else None,
                revenue=nz.parse_revenue(raw[f"{market}_rev"]) if f"{market}_rev" in raw else None,
                announcement_counts=ann_counts,
                previous=previous,
            )
        rows.sort(key=lambda r: r["symbol"])
        write_json(store, daily_path(d), rows)

    indices = [i for i in (nz.parse_twse_index(raw.get("twse_index", [])), nz.parse_tpex_index(raw.get("tpex_index", []), day)) if i]
    indices = [i for i in indices if i["date"] == d]
    stale = sorted(set(failed) - {"holidays"})
    for code, source in (("TAIEX", "twse_index"), ("TPEX", "tpex_index")):
        if not any(i["code"] == code for i in indices) and source not in stale:
            stale.append(source)

    snapshot = build_and_publish(
        store,
        d,
        weights=settings.attention_weights,
        news_ok=news_ok,
        indices=indices,
        announcements=announcements,
        recent_announcements=load_recent_announcements(store, d, ANNOUNCEMENT_PARSERS),
        stale_sources=stale,
    )

    ai = ai_daily.generate_market_daily(snapshot, generate, settings.gemini_model)
    write_json(store, ai_daily_path(d), ai)

    return {
        **summary,
        "result": "built",
        "counts": {s: len(v) for s, v in raw.items()} | {"yahoo_rss": len(news), "rows": len(rows)},
        "failedSources": sorted(failed),
        "aiStatus": ai["status"],
        "elapsedSeconds": round(time.monotonic() - started, 1),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="每日快照 Job")
    parser.add_argument("--force", action="store_true", help="已處理過也重建")
    parser.add_argument("--allow-past", action="store_true", help="本機開發：接受不是今天的最新資料")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    from dotenv import load_dotenv

    from app.core.config import BACKEND_DIR

    load_dotenv(BACKEND_DIR / ".env")
    settings = get_settings()
    generate = (
        ai_daily.gemini_generator(settings) if settings.gemini_api_key and settings.gemini_model else None
    )
    with make_client() as client:
        try:
            summary = run_daily(
                get_store(settings),
                client=client,
                settings=settings,
                force=args.force,
                allow_past=args.allow_past,
                generate=generate,
            )
        except JobFailed as exc:
            print(json.dumps({"stage": "daily_job", "result": "failed", "reason": str(exc)}, ensure_ascii=False))
            return 1
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
