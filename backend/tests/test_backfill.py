from datetime import date, timedelta

import pytest

from app.market.jobs import backfill as bf
from app.market.snapshots import INDEX, LATEST, daily_path, news_path, snapshot_path
from app.market.sources import fugle
from app.market.store import read_json, write_json
from tests.conftest import DATA_DATE, previous_weekdays


def fake_candles(calls):
    days = previous_weekdays(DATA_DATE, 30) + [DATA_DATE]

    def fetch(_client, api_key, symbol, start, end):
        assert api_key == "test-key" and (end - start).days == 364
        calls.append(symbol)
        if symbol == "1101":
            raise RuntimeError("boom")
        return [
            {"date": d.isoformat(), "open": 10, "high": 11, "low": 9, "close": 10 + i * 0.1, "volume": 1000 + i, "turnover": 10000}
            for i, d in enumerate(days)
        ]

    return fetch


def _news(_client, day):
    return [{"newsId": int(day.strftime("%Y%m%d")), "title": "t", "publishAt": 1, "stock": ["2330"]}]


class NoWait(fugle.Pacer):
    def __init__(self):
        super().__init__(0)

    def wait(self):
        pass


def _run(store, settings, client, calls, **kwargs):
    return bf.run_backfill(
        store,
        client=client,
        settings=settings,
        pacer=NoWait(),
        fetch_news=_news,
        fetch_candles=fake_candles(calls),
        **kwargs,
    )


def test_backfill_writes_daily_and_snapshots(store, settings, client_factory):
    sentinel = [{"symbol": "2330", "name": "台積電", "market": "TSE", "is_etf": False, "industry": "24", "close": 1.0, "volume": 1, "value": 1, "change_pct": 0.0}]
    write_json(store, daily_path("2026-11-30"), sentinel)  # daily Job 的資料不覆蓋
    daily_snapshot = {"date": "2026-11-30", "indices": [{"code": "TAIEX"}], "from": "daily"}
    write_json(store, snapshot_path("2026-11-30"), daily_snapshot)
    write_json(store, INDEX, {"dates": ["2026-11-30"]})
    calls = []
    summary = _run(store, settings, client_factory(), calls, snapshots=5, news_days=3)

    assert summary["failed"] == ["1101"] and summary["done"] == summary["symbols"] - 1
    assert read_json(store, daily_path("2026-11-30")) == sentinel

    first = previous_weekdays(DATA_DATE, 30)[0].isoformat()
    rows = {r["symbol"]: r for r in read_json(store, daily_path(first))}
    assert rows["2330"]["industry"] == "24" and rows["0050"]["industry"] == "00" and rows["0050"]["is_etf"]
    assert rows["2330"]["change"] is None  # 第一根沒有前一日收盤
    day2 = previous_weekdays(DATA_DATE, 30)[1].isoformat()
    assert read_json(store, daily_path(day2))[0]["change_pct"] is not None

    friday = (DATA_DATE - timedelta(days=3)).isoformat()
    assert read_json(store, news_path(friday)) is None  # 只回補 3 天
    assert read_json(store, news_path("2026-11-28"))[0]["stocks"] == ["2330"]

    assert summary["snapshotsBuilt"] == 4 and len(read_json(store, INDEX)["dates"]) == 5
    assert read_json(store, snapshot_path("2026-11-30")) == daily_snapshot  # daily 的快照不被覆蓋
    assert read_json(store, LATEST) is None  # backfill 不移動 latest


def test_backfill_resumes_from_checkpoint(store, settings, client_factory):
    calls = []
    _run(store, settings, client_factory(), calls, snapshots=0, news_days=0)
    first = len(calls)
    calls.clear()
    _run(store, settings, client_factory(), calls, snapshots=0, news_days=0)
    assert calls == ["1101"] and first > 1  # 只重試失敗的


def test_backfill_stops_after_consecutive_failures(store, settings, client_factory):
    def always_fail(*_args):
        raise RuntimeError("401")

    with pytest.raises(SystemExit):
        bf.run_backfill(
            store, client=client_factory(), settings=settings, pacer=NoWait(), fetch_news=_news, fetch_candles=always_fail
        )
    assert len(read_json(store, bf.CHECKPOINT)["failed"]) == bf.MAX_CONSECUTIVE_FAILURES


def test_backfill_requires_key(store, settings, client_factory):
    from dataclasses import replace

    with pytest.raises(SystemExit):
        bf.run_backfill(store, client=client_factory(), settings=replace(settings, fugle_api_key=""))


def test_volume_factor():
    candles = [{"date": "2026-11-30", "volume": 67300}]
    assert bf.volume_factor(candles, date(2026, 11, 30), 67300182) == 1000
    assert bf.volume_factor([{"date": "2026-11-30", "volume": 67300182}], date(2026, 11, 30), 67300182) == 1
    assert bf.volume_factor([], date(2026, 11, 30), 1) == 1


def test_pacer_spaces_calls():
    now = [0.0]
    slept = []
    pacer = fugle.Pacer(1.1, clock=lambda: now[0], sleep=lambda s: (slept.append(s), now.__setitem__(0, now[0] + s)))
    pacer.wait()
    now[0] += 0.5
    pacer.wait()
    assert slept == [pytest.approx(0.6)]


def test_fugle_rejects_range_of_one_year():
    with pytest.raises(ValueError):
        fugle.fetch_daily_candles(None, "k", "2330", date(2025, 11, 30), date(2026, 11, 30))
