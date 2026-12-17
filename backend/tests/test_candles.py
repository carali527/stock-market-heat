import asyncio
from datetime import date, timedelta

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
    service,
    tf="D",
    start=date(2026, 6, 1),
    end=date(2026, 11, 30),
    market_open=False,
    snapshot="2026-11-30",
    today=TODAY,
    ip=None,
):
    return asyncio.run(
        service.candles("2330", tf, start, end, snapshot_date=snapshot, market_open=market_open, today=today, ip=ip)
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
    assert fr.default_range("M", latest)[0] == date(2023, 11, 30)  # 月 K 預設近 3 年，和 UI 一致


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


# ---------- 盤後當天收盤（SPEC §3.5、ADR 0017）----------

QUOTE_DAY = date(2026, 12, 7)


def make_quote_service(rows):
    calls = []

    async def fetch(kind, symbol, params):
        calls.append((kind, symbol, params))
        return {"data": rows}

    clock = Clock()
    return fr.CandleService("key", fetch=fetch, clock=clock), calls, clock


def bar(day, close):
    return {"date": day, "open": close, "high": close, "low": close, "close": close, "volume": 1000}


def quote(service):
    return asyncio.run(service.daily_quote("3581", QUOTE_DAY))


def test_daily_quote_is_todays_bar_with_change_from_previous_close():
    service, calls, _ = make_quote_service([bar("2026-12-04", 100), bar("2026-12-07", 103)])
    assert quote(service) == {"date": "2026-12-07", "close": 103, "change": 3.0, "changePct": 3.0}
    assert calls[0][2] == {"timeframe": "D", "from": "2026-11-23", "to": "2026-12-07"}


def test_daily_quote_without_previous_bar_has_no_change():
    service, _, _ = make_quote_service([bar("2026-12-07", 103)])
    assert quote(service) == {"date": "2026-12-07", "close": 103, "change": None, "changePct": None}


def test_daily_quote_waits_for_todays_bar_then_retries_after_a_minute():
    rows = [bar("2026-12-04", 100)]
    service, calls, clock = make_quote_service(rows)
    assert quote(service) is None
    assert quote(service) is None  # 空的結果也會快取，不會每次都查
    assert len(calls) == 1
    clock.now += 61
    rows.append(bar("2026-12-07", 103))
    assert quote(service)["close"] == 103 and len(calls) == 2


def test_daily_quote_is_cached_for_the_day():
    service, calls, _ = make_quote_service([bar("2026-12-04", 100), bar("2026-12-07", 103)])
    quote(service)
    quote(service)
    assert len(calls) == 1


def test_daily_quote_needs_api_key():
    service, calls, _ = make_quote_service([bar("2026-12-07", 103)])
    service.api_key = ""
    assert quote(service) is None and calls == []


def test_daily_quote_leaves_budget_for_candles():
    service, calls, _ = make_quote_service([bar("2026-12-07", 103)])
    service.bucket.tokens = float(fr.QUOTE_RESERVE)
    assert quote(service) is None and calls == []


def test_daily_quote_upstream_failure_falls_back_to_none():
    calls = []

    async def fetch(kind, symbol, params):
        calls.append(symbol)
        raise ApiError(429, "RATE_LIMITED", "K 線查詢次數已達上限，請稍後再試")

    service = fr.CandleService("key", fetch=fetch, clock=Clock())
    assert quote(service) is None and quote(service) is None
    assert len(calls) == 1


# ---------- 日 K 快取：區間包含今天只快取一分鐘（ADR 0018）----------

LIVE_DAY = date(2026, 12, 7)


def make_daily_service(rows):
    """假的富果日 K：每次查詢回傳 rows 目前的內容，測試可以中途加入新的一天。"""
    calls = []

    async def fetch(kind, symbol, params):
        calls.append((kind, symbol, params))
        return {"data": list(rows)}

    clock = Clock()
    return fr.CandleService("key", fetch=fetch, clock=clock), calls, clock


def test_daily_range_including_today_picks_up_todays_bar_after_a_minute():
    """盤中先查，收盤後富果併入今天的日 K：超過一分鐘再查就拿得到，不會卡到隔天。"""
    rows = [bar("2026-12-04", 100), bar("2026-12-06", 102)]
    service, calls, clock = make_daily_service(rows)
    args = dict(start=date(2026, 6, 1), end=LIVE_DAY, snapshot="2026-12-04", today=LIVE_DAY)
    assert get(service, **args)[-1]["time"] == "2026-12-06"
    rows.append(bar("2026-12-07", 103))  # 收盤後富果併入當天
    clock.now += 30
    assert get(service, **args)[-1]["time"] == "2026-12-06" and len(calls) == 1
    clock.now += 4 * 3600  # 14:00
    assert get(service, **args)[-1]["time"] == "2026-12-07" and len(calls) == 2


@pytest.mark.parametrize("tf", ["D", "W", "M"])
def test_daily_range_including_today_is_cached_for_a_minute(tf):
    service, calls, clock = make_daily_service([bar("2026-12-04", 100)])
    args = dict(tf=tf, start=date(2026, 6, 1), end=LIVE_DAY, snapshot="2026-12-04", today=LIVE_DAY)
    get(service, **args)
    clock.now += 59
    get(service, **args)
    assert len(calls) == 1
    clock.now += 1
    get(service, **args)
    assert len(calls) == 2


def test_daily_range_in_the_past_is_cached_for_a_day():
    service, calls, clock = make_daily_service([bar("2026-11-30", 99)])
    args = dict(start=date(2026, 6, 1), end=date(2026, 11, 30), snapshot="2026-11-30", today=LIVE_DAY)
    get(service, **args)
    clock.now += 23 * 3600
    get(service, **args)
    assert len(calls) == 1
    clock.now += 3600
    get(service, **args)
    assert len(calls) == 2


END = date(2026, 11, 30)


def test_daily_range_longer_than_six_years_is_rejected():
    service, calls, _ = make_service()
    with pytest.raises(ApiError) as err:
        get(service, start=END - timedelta(days=fr.MAX_DAILY_RANGE_DAYS + 1), end=END)
    assert err.value.status_code == 422
    assert calls == []


def test_six_year_daily_range_is_allowed():
    service, calls, _ = make_service()
    start = END - timedelta(days=fr.MAX_DAILY_RANGE_DAYS)
    assert get(service, start=start, end=END)
    assert len(calls) == len(fr.chunks(start, END))


def test_six_year_daily_range_fits_in_one_ip_budget():
    # 區間上限要保證：一個請求扣掉的段數，不會超過單一 IP 每分鐘的額度，否則那個 IP 永遠拿不到資料
    assert len(fr.chunks(END - timedelta(days=fr.MAX_DAILY_RANGE_DAYS), END)) <= fr.IP_CALLS_PER_MINUTE


def _distinct_range(i):
    """每個 i 都是不同的區間（快取不會命中），而且只要一次富果呼叫。"""
    return dict(start=date(2026, 1, 1) + timedelta(days=i), end=END)


def test_repeated_range_from_one_ip_costs_one_call():
    service, calls, _ = make_service()
    for _ in range(30):
        get(service, ip="1.1.1.1")
    assert len(calls) == 1


def test_one_ip_is_limited_per_minute_on_upstream_calls():
    service, calls, _ = make_service()
    for i in range(fr.IP_CALLS_PER_MINUTE):
        get(service, ip="1.1.1.1", **_distinct_range(i))
    with pytest.raises(ApiError) as err:
        get(service, ip="1.1.1.1", **_distinct_range(fr.IP_CALLS_PER_MINUTE))
    assert err.value.status_code == 429
    assert int(err.value.headers["Retry-After"]) >= 1
    assert len(calls) == fr.IP_CALLS_PER_MINUTE


def test_other_ips_are_not_affected_by_one_ip_budget():
    service, calls, _ = make_service()
    for i in range(fr.IP_CALLS_PER_MINUTE):
        get(service, ip="1.1.1.1", **_distinct_range(i))
    get(service, ip="2.2.2.2", start=date(2026, 3, 1), end=END)
    assert len(calls) == fr.IP_CALLS_PER_MINUTE + 1


def test_ip_budget_refills_after_a_minute():
    service, calls, clock = make_service()
    for i in range(fr.IP_CALLS_PER_MINUTE):
        get(service, ip="1.1.1.1", **_distinct_range(i))
    clock.now += 60
    get(service, ip="1.1.1.1", **_distinct_range(fr.IP_CALLS_PER_MINUTE))
    assert len(calls) == fr.IP_CALLS_PER_MINUTE + 1


def test_ip_rejected_request_does_not_spend_the_global_bucket():
    service, _, _ = make_service()
    for i in range(fr.IP_CALLS_PER_MINUTE):
        get(service, ip="1.1.1.1", **_distinct_range(i))
    before = service.bucket.available()
    with pytest.raises(ApiError):
        get(service, ip="1.1.1.1", **_distinct_range(fr.IP_CALLS_PER_MINUTE))
    assert service.bucket.available() == pytest.approx(before)


def test_requests_without_ip_only_use_the_global_bucket():
    # 內部呼叫（AI 的 K 線、盤後收盤價）沒有 IP，不受每 IP 額度限制，仍受全站額度限制
    service, calls, _ = make_service()
    for i in range(fr.IP_CALLS_PER_MINUTE + 5):
        get(service, **_distinct_range(i))
    assert len(calls) == fr.IP_CALLS_PER_MINUTE + 5


def test_cancelled_owner_lets_waiting_request_retry():
    calls = []

    async def fetch(kind, symbol, params):
        calls.append(1)
        await asyncio.sleep(0.2)
        return {"data": [{"date": params["to"], "open": 1, "high": 2, "low": 1, "close": 2, "volume": 100}]}

    service = fr.CandleService("key", fetch=fetch, clock=Clock())
    args = dict(snapshot_date="x", market_open=False)

    async def scenario():
        owner = asyncio.create_task(service.candles("2330", "D", date(2026, 6, 1), date(2026, 11, 30), **args))
        await asyncio.sleep(0.05)
        waiter = asyncio.create_task(service.candles("2330", "D", date(2026, 6, 1), date(2026, 11, 30), **args))
        await asyncio.sleep(0.01)
        owner.cancel()
        with pytest.raises(asyncio.CancelledError):
            await owner
        return await asyncio.wait_for(waiter, 2)  # 修正前這裡會一直等

    rows = asyncio.run(scenario())
    assert len(rows) == 1 and len(calls) == 2


def test_concurrent_daily_quote_requests_share_one_fetch():
    calls = []
    rows = [bar("2026-12-04", 100), bar("2026-12-07", 103)]

    async def fetch(kind, symbol, params):
        calls.append(1)
        await asyncio.sleep(0.05)  # 讓三個請求真的同時進行
        return {"data": rows}

    service = fr.CandleService("key", fetch=fetch, clock=Clock())

    async def scenario():
        return await asyncio.gather(*(service.daily_quote("3581", QUOTE_DAY) for _ in range(3)))

    results = asyncio.run(scenario())
    assert len(calls) == 1
    assert results[0] == results[1] == results[2] == {"date": "2026-12-07", "close": 103, "change": 3.0, "changePct": 3.0}


def test_non_json_fugle_response_is_502():
    """富果回 200 但不是 JSON（例如維護頁）：回 502 的統一錯誤，不是 500。"""
    import httpx2 as httpx

    service = fr.CandleService("key")
    service._client = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, text="<html>")))
    with pytest.raises(ApiError) as exc:
        asyncio.run(service.candles("2330", "D", date(2026, 1, 1), date(2026, 1, 10), snapshot_date="2026-01-10", market_open=False))
    assert exc.value.status_code == 502
