"""管線測試（SPEC §13）：用錄製的回應跑一次 daily，檢查快照、冪等、休市、單一來源失敗。"""

import json
from datetime import datetime

import httpx2 as httpx
import pytest

from app.core.timeutil import TAIPEI
from app.market.jobs import daily as daily_job
from app.market.jobs.daily import JobFailed, run_daily
from app.market.snapshots import HOLIDAYS, INDEX, LATEST, ai_daily_path, daily_path, raw_path, snapshot_path
from app.market.sources import exchange
from app.market.sources.http import make_client
from app.market.store import read_json, write_json
from tests.conftest import DATA_DATE, fake_news, load_fixture, seed_history

AFTER_CLOSE = datetime(2026, 11, 30, 18, 0, tzinfo=TAIPEI)


def _run(store, settings, client, **kwargs):
    kwargs.setdefault("now", AFTER_CLOSE)
    kwargs.setdefault("fetch_news", lambda _c: fake_news())
    return run_daily(store, client=client, settings=settings, **kwargs)


def _snapshot(store):
    return read_json(store, snapshot_path(DATA_DATE.isoformat()))


def test_builds_snapshot_from_fixtures(store, settings, client_factory):
    seed_history(store)
    summary = _run(store, settings, client_factory())

    assert summary["result"] == "built" and summary["dataDate"] == "2026-11-30"
    assert summary["failedSources"] == [] and summary["aiStatus"] == "failed"

    snap = _snapshot(store)
    rows = {r["symbol"]: r for r in snap["rows"]}
    assert set(rows) >= {"2330", "9103", "0050", "6488", "00679B"}
    assert "01001T" not in rows and "700019" not in rows

    tsmc = rows["2330"]
    assert tsmc["industry"] == "24" and tsmc["industry_name"] == "半導體業"
    assert tsmc["pe"] == 23.21 and tsmc["revenue_month"] == "2026-10"
    assert tsmc["ma60"] is not None and tsmc["volume_ratio_5d"] > 1.5 and tsmc["rsi14"] is not None
    parts = tsmc["attention_parts"]
    assert "news" not in parts and tsmc["attention"] == pytest.approx(parts["volume"] + parts["move"], abs=1e-3)

    # ETF 不計關注度、不進個股排行，但在 ETF 排行
    assert rows["0050"]["attention"] is None and rows["0050"]["attention_rank"] is None
    assert "0050" not in snap["rankings"]["gainers"] and "0050" in snap["rankings"]["etf"]
    assert "0050" not in snap["attentionTop"]
    assert all(i["code"] != "00" for i in snap["industries"])

    ranks = [rows[s]["attention_rank"] for s in snap["attentionTop"]]
    assert ranks == list(range(1, len(ranks) + 1))

    assert [i["code"] for i in snap["indices"]] == ["TAIEX", "TPEX"]
    assert snap["breadth"]["up"] + snap["breadth"]["down"] + snap["breadth"]["flat"] == sum(
        1 for r in snap["rows"] if not r["is_etf"] and r["close"] is not None
    )
    assert snap["totalValueVs5dPct"] is not None
    assert snap["staleSources"] == [] and snap["newsDegraded"] is False
    assert len(snap["announcements"]) == 4

    assert read_json(store, LATEST)["date"] == "2026-11-30"
    assert read_json(store, INDEX)["dates"][0] == "2026-11-30"
    assert "2027-02-02" in read_json(store, HOLIDAYS)
    assert read_json(store, ai_daily_path("2026-11-30"))["status"] == "failed"


def test_idempotent_and_force(store, settings, client_factory):
    seed_history(store)
    assert _run(store, settings, client_factory())["result"] == "built"
    assert _run(store, settings, client_factory())["result"] == "already_done"

    write_json(store, daily_path("2026-11-30"), read_json(store, daily_path("2026-11-30"))[:3])
    summary = _run(store, settings, client_factory(), force=True)
    assert summary["result"] == "built" and summary["counts"]["rows"] > 3  # --force 重新正規化


def test_next_morning_catches_up_previous_trading_day(store, settings, client_factory):
    # 證交所晚上才更新：當晚兩次都沒趕上，隔天早上補產生前一個交易日的快照（§7.6）
    next_morning = datetime(2026, 12, 1, 7, 0, tzinfo=TAIPEI)
    summary = _run(store, settings, client_factory(), now=next_morning)
    assert summary["result"] == "built" and summary["dataDate"] == "2026-11-30"
    assert read_json(store, LATEST)["date"] == "2026-11-30"


def test_previous_day_already_built_is_skipped(store, settings, client_factory):
    assert _run(store, settings, client_factory())["result"] == "built"
    # 隔天 18:00 交易所還停在前一天：前一天已經有快照，等下一次排程
    evening = datetime(2026, 12, 1, 18, 0, tzinfo=TAIPEI)
    summary = _run(store, settings, client_factory(), now=evening)
    assert summary["result"] == "skipped" and summary["reason"] == "交易所尚未更新"

    write_json(store, HOLIDAYS, ["2026-12-01"])
    assert _run(store, settings, client_factory(), now=evening)["reason"] == "休市"


def test_skips_when_data_is_more_than_one_trading_day_old(store, settings, client_factory):
    # 中間隔了一個交易日（12/01）：資料過期，不產生
    later = datetime(2026, 12, 2, 18, 0, tzinfo=TAIPEI)
    summary = _run(store, settings, client_factory(), now=later)
    assert summary["result"] == "skipped" and summary["reason"] == "交易所尚未更新"
    assert not store.exists(snapshot_path("2026-11-30"))

    # 中間只隔休市日：仍是最近一個交易日，可以補
    write_json(store, HOLIDAYS, ["2026-12-01"])
    assert _run(store, settings, client_factory(), now=later)["result"] == "built"


def test_allow_past_accepts_any_latest_data(store, settings, client_factory):
    later = datetime(2026, 12, 4, 18, 0, tzinfo=TAIPEI)
    assert _run(store, settings, client_factory(), now=later, allow_past=True)["result"] == "built"


def test_day_source_failure_fails_job(store, settings, client_factory):
    with pytest.raises(JobFailed):
        _run(store, settings, client_factory({"tpex_day": 503}))


def test_single_source_failure_carries_previous(store, settings, client_factory):
    seed_history(store)
    summary = _run(store, settings, client_factory({"twse_rev": 500, "twse_index": 500}))
    assert summary["result"] == "built"
    snap = _snapshot(store)
    assert snap["staleSources"] == ["twse_index", "twse_rev"]
    rows = {r["symbol"]: r for r in snap["rows"]}
    assert rows["2330"]["revenue_month"] == "2026-09"  # 沿用前一期
    assert rows["6488"]["revenue_month"] == "2026-10"  # 上櫃不受影響
    assert [i["code"] for i in snap["indices"]] == ["TPEX"]


def test_news_failure_only_affects_news_list(store, settings, client_factory):
    seed_history(store)

    def broken(_client):
        raise RuntimeError("yahoo down")

    _run(store, settings, client_factory(), fetch_news=broken)
    snap = _snapshot(store)
    assert snap["newsDegraded"] is True and "yahoo_rss" in snap["staleSources"]
    scored = [r for r in snap["rows"] if r["attention"] is not None]
    assert scored and all("news" not in r["attention_parts"] for r in scored)


def test_empty_news_feed_counts_as_failed(store, settings, client_factory):
    seed_history(store)
    _run(store, settings, client_factory(), fetch_news=lambda _client: [])
    snap = _snapshot(store)
    assert snap["newsDegraded"] is True and "yahoo_rss" in snap["staleSources"]
    assert snap["news"] == []


def _announcements_dated(roc_date: str) -> httpx.Client:
    """重大訊息的發言日期改成民國年 roc_date（模擬交易所的公告清單已經是之後的公告）。"""
    by_url = {url: name for name, url in exchange.SOURCES.items()}

    def handler(request: httpx.Request) -> httpx.Response:
        name = by_url.get(str(request.url).split("?")[0])
        if name is None:
            return httpx.Response(404)
        rows = load_fixture(name)
        if name in ("twse_ann", "tpex_ann"):
            rows = [{**r, "發言日期": roc_date} for r in rows]
        return httpx.Response(200, json=rows)

    return make_client(httpx.MockTransport(handler))


def test_announcements_after_the_data_day_are_not_saved(store, settings):
    # 補建 11/30 的快照時，交易所的公告清單已經是 12/6：不採用、不覆寫 11/30 的公告檔，快照標記為失效
    seed_history(store)
    kept = [{"id": "kept"}]
    write_json(store, raw_path("twse_ann", DATA_DATE.isoformat()), kept)
    with _announcements_dated("1151206") as client:
        summary = _run(store, settings, client)

    assert summary["result"] == "built"
    assert {"twse_ann", "tpex_ann"} <= set(summary["failedSources"])
    snap = _snapshot(store)
    assert snap["announcements"] == []
    assert {"twse_ann", "tpex_ann"} <= set(snap["staleSources"])
    assert read_json(store, raw_path("twse_ann", DATA_DATE.isoformat())) == kept
    assert not store.exists(raw_path("tpex_ann", DATA_DATE.isoformat()))


def test_ai_daily_ready_with_generator(store, settings, client_factory):
    seed_history(store)
    sections = [{"title": t, "text": f"{t}內容"} for t in ("整體", "產業", "關注焦點", "留意事項")]
    prompts = []

    def generate(system, user):
        prompts.append(user)
        return json.dumps({"sections": sections}, ensure_ascii=False)

    assert _run(store, settings, client_factory(), generate=generate)["aiStatus"] == "ready"
    assert read_json(store, ai_daily_path("2026-11-30"))["sections"] == sections
    assert "台積電" in prompts[0] and "| 指數 |" in prompts[0]


SECTIONS = [{"title": t, "text": f"{t}內容"} for t in ("整體", "產業", "關注焦點", "留意事項")]


def _gemini_ok(prompts):
    def generate(_system, user):
        prompts.append(user)
        return json.dumps({"sections": SECTIONS}, ensure_ascii=False)

    return generate


def _gemini_down(prompts):
    def generate(_system, user):
        prompts.append(user)
        raise RuntimeError("gemini timeout")

    return generate


def _tpex_dated(roc_date: str) -> httpx.Client:
    """上櫃日成交資料的日期改成民國年 roc_date，其他來源照常（模擬上市、上櫃日期不同）。"""
    by_url = {url: name for name, url in exchange.SOURCES.items()}

    def handler(request: httpx.Request) -> httpx.Response:
        name = by_url.get(str(request.url).split("?")[0])
        if name is None:
            return httpx.Response(404)
        rows = load_fixture(name)
        if name == "tpex_day":
            rows = [{**r, "Date": roc_date} for r in rows]
        return httpx.Response(200, json=rows)

    return make_client(httpx.MockTransport(handler))


def test_failed_ai_is_retried_without_rebuilding_snapshot(store, settings, client_factory, monkeypatch):
    seed_history(store)
    first, second = [], []
    assert _run(store, settings, client_factory(), generate=_gemini_down(first))["aiStatus"] == "failed"

    def no_rebuild(*_args, **_kwargs):
        raise AssertionError("快照已經存在，不應該重建")

    monkeypatch.setattr(daily_job, "build_and_publish", no_rebuild)
    summary = _run(store, settings, client_factory(), generate=_gemini_ok(second))
    assert summary["result"] == "ai_retried" and summary["aiStatus"] == "ready"
    assert read_json(store, ai_daily_path("2026-11-30"))["sections"] == SECTIONS
    assert second[0] == first[0]  # 從儲存的快照重建的提示詞，和第一次從記憶體中的快照建的一樣


def test_evening_retry_runs_even_when_the_two_exchanges_disagree(store, settings, client_factory):
    seed_history(store)
    assert _run(store, settings, client_factory(), generate=_gemini_down([]))["aiStatus"] == "failed"

    # 隔天 18:00：上櫃已經是 12/1、上市還是 11/30，原本會回傳 not_ready
    evening = datetime(2026, 12, 1, 18, 0, tzinfo=TAIPEI)
    with _tpex_dated("1151201") as client:
        assert _run(store, settings, client, now=evening)["result"] == "not_ready"
    with _tpex_dated("1151201") as client:
        summary = _run(store, settings, client, now=evening, generate=_gemini_ok([]))
    assert summary["result"] == "ai_retried" and summary["aiStatus"] == "ready"


def test_ready_ai_is_not_generated_again(store, settings, client_factory):
    seed_history(store)
    prompts = []
    assert _run(store, settings, client_factory(), generate=_gemini_ok(prompts))["aiStatus"] == "ready"
    assert _run(store, settings, client_factory(), generate=_gemini_ok(prompts))["result"] == "already_done"
    assert len(prompts) == 1


def test_without_gemini_key_failed_ai_is_not_retried(store, settings, client_factory):
    seed_history(store)
    _run(store, settings, client_factory())  # 沒有 Gemini 設定：市場解讀是 failed
    assert _run(store, settings, client_factory())["result"] == "already_done"
    assert read_json(store, ai_daily_path("2026-11-30"))["status"] == "failed"
