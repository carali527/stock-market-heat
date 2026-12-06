import asyncio
from datetime import date

import pytest

from app.core.errors import ApiError
from app.services import fugle_rest as fr


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def make_service(intraday_rows=None, missing=()):
    """假的富果：歷史端點依區間回傳；intraday 回傳當天；missing 裡的日期回 404（空資料）。"""
    calls = []

    async def fetch(kind, symbol, params):
        calls.append((kind, symbol, params))
        tf = params["timeframe"]
        if kind == "intraday":
            return {"data": intraday_rows if intraday_rows is not None else []}
        if params["from"] in missing:
            return {"data": []}
        if tf in fr.MINUTE_TF:
            rows = [{"date": f"{params['from']}T09:00:00.000+08:00", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 7}]
        else:
            rows = [{"date": params["to"], "open": 1, "high": 2, "low": 1, "close": 2, "volume": 100}]
        return {"data": rows}

    clock = Clock()
    return fr.CandleService("key", fetch=fetch, clock=clock), calls, clock


TODAY = date(2026, 12, 2)


def get(
    service, tf="D", start=date(2026, 6, 1), end=date(2026, 11, 30), market_open=False, snapshot="2026-11-30", today=TODAY
):
    return asyncio.run(
        service.candles("2330", tf, start, end, snapshot_date=snapshot, market_open=market_open, today=today)
    )


def test_chunks_split_ranges_over_one_year():
    parts = fr.chunks(date(2024, 1, 1), date(2026, 11, 30))
    assert parts[0] == (date(2024, 1, 1), date(2024, 12, 29))
    assert all((e - s).days < 364 for s, e in parts)
    assert parts[-1][1] == date(2026, 11, 30)
    assert all(parts[i][1].toordinal() + 1 == parts[i + 1][0].toordinal() for i in range(len(parts) - 1))


def test_long_range_is_merged_into_one_response():
    service, calls, _ = make_service()
    rows = get(service, start=date(2024, 1, 1))
    assert len(calls) == 3 and len(rows) == 3
    assert [r["time"] for r in rows] == sorted(r["time"] for r in rows)


def test_minute_volume_converted_to_shares():
    service, _, _ = make_service()
    rows = get(service, tf="5", start=date(2026, 11, 30), end=date(2026, 11, 30))
    assert rows[0]["volume"] == 7000
    assert get(service)[0]["volume"] == 100  # 日 K 本來就是股數


def test_daily_cache_follows_snapshot_date():
    service, calls, _ = make_service()
    get(service)
    get(service)
    assert len(calls) == 1
    get(service, snapshot="2026-12-01")
    assert len(calls) == 2


def test_minute_cache_30s_while_open():
    service, calls, clock = make_service()
    args = dict(tf="1", start=date(2026, 11, 30), end=date(2026, 11, 30), market_open=True)
    get(service, **args)
    clock.now += 29
    get(service, **args)
    assert len(calls) == 1
    clock.now += 1
    get(service, **args)
    assert len(calls) == 2


def test_minute_range_limit():
    service, _, _ = make_service()
    with pytest.raises(ApiError) as exc:
        get(service, tf="1", start=date(2026, 10, 1), end=date(2026, 11, 30))
    assert exc.value.status_code == 422


def test_token_bucket_returns_429_with_retry_after():
    service, _, clock = make_service()
    service.bucket = fr.TokenBucket(2, clock)
    get(service, snapshot="a")
    get(service, snapshot="b")
    with pytest.raises(ApiError) as exc:
        get(service, snapshot="c")
    assert exc.value.status_code == 429 and int(exc.value.headers["Retry-After"]) >= 1
    clock.now += 30  # 每分鐘 2 次 → 30 秒回補 1 次
    get(service, snapshot="d")


def test_concurrent_identical_requests_share_one_fetch():
    service, calls, _ = make_service()

    async def scenario():
        return await asyncio.gather(
            *(
                service.candles("2330", "D", date(2026, 6, 1), date(2026, 11, 30), snapshot_date="x", market_open=False)
                for _ in range(3)
            )
        )

    results = asyncio.run(scenario())
    assert len(calls) == 1 and results[0] == results[2]


def test_missing_key_is_503():
    service = fr.CandleService("")
    with pytest.raises(ApiError) as exc:
        get(service)
    assert exc.value.status_code == 503


def test_default_ranges():
    latest = date(2026, 11, 30)
    assert fr.default_range("1", latest) == (latest, latest)
    assert fr.default_range("D", latest)[0] == date(2026, 5, 31)


# ---------- 當天分 K 走 intraday（2026-12-02 實測：歷史端點收盤後一段時間內查不到當天） ----------

INTRADAY = [
    {"date": "2026-12-02T09:00:00.000+08:00", "open": 2, "high": 2, "low": 2, "close": 2, "volume": 5},
    {"date": "2026-12-02T09:05:00.000+08:00", "open": 3, "high": 3, "low": 3, "close": 3, "volume": 6},
]


def test_today_minute_candles_come_from_intraday():
    service, calls, _ = make_service(intraday_rows=INTRADAY)
    rows = get(service, tf="5", start=TODAY, end=TODAY)
    assert [c[0] for c in calls] == ["intraday"]
    assert [r["time"] for r in rows] == [r["date"] for r in INTRADAY]
    assert rows[0]["volume"] == 5000  # intraday 分 K 也是張，換算成股


def test_range_spanning_today_merges_history_and_intraday():
    service, calls, _ = make_service(intraday_rows=INTRADAY)
    rows = get(service, tf="60", start=date(2026, 11, 30), end=TODAY)
    assert [c[0] for c in calls] == ["historical", "intraday"]
    assert calls[0][2] == {"timeframe": "60", "from": "2026-11-30", "to": "2026-12-01"}
    assert {r["time"][:10] for r in rows} == {"2026-11-30", "2026-12-02"}


def test_past_minute_range_uses_history_only():
    service, calls, _ = make_service(intraday_rows=INTRADAY)
    get(service, tf="1", start=date(2026, 12, 1), end=date(2026, 12, 1))
    assert [c[0] for c in calls] == ["historical"]


def test_not_found_is_empty_not_error():
    service, _, _ = make_service(missing=("2026-11-28",))
    assert get(service, tf="5", start=date(2026, 11, 28), end=date(2026, 11, 28)) == []


def test_intraday_rows_outside_range_are_dropped():
    """休市日查 intraday 可能拿到前一個交易日，不能混進使用者選的日期。"""
    friday = [{**INTRADAY[0], "date": "2026-11-27T09:00:00.000+08:00"}]
    service, _, _ = make_service(intraday_rows=friday)
    saturday = date(2026, 11, 28)
    assert get(service, tf="5", start=saturday, end=saturday, today=saturday) == []


def test_minute_cache_is_per_day():
    service, calls, _ = make_service(intraday_rows=INTRADAY)
    get(service, tf="5", start=TODAY, end=TODAY)
    get(service, tf="5", start=TODAY, end=TODAY)
    assert len(calls) == 1
