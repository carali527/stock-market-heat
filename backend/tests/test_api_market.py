"""API 測試（SPEC §13）：FastAPI TestClient + LocalStore 上的 fixture 快照。"""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import create_app
from app.market.snapshots import INDEX, ai_daily_path, publish_snapshot, snapshot_path
from app.market.store import read_json, write_json
from app.services import snapshots as svc

STOCK_ROW_KEYS = {
    "symbol", "name", "market", "industry", "industryName", "isEtf", "close", "change", "changePct",
    "volume", "value", "volumeRatio5d", "attention", "attentionRank", "attentionParts",
}


def test_health_reports_snapshot_date(api):
    body = api.get("/health").json()
    assert body["status"] == "ok" and body["snapshotDate"] == "2026-11-30" and "fugle" in body


def test_dates(api):
    body = api.get("/api/market/dates").json()
    assert body == {"latest": "2026-11-30", "dates": ["2026-11-30"]}


def test_overview_shape(api):
    res = api.get("/api/market/overview")
    assert res.status_code == 200 and res.headers["x-request-id"]
    body = res.json()
    assert body["asOf"] == "2026-11-30" and body["isLatest"] is True
    assert body["marketStatus"] in {"closed_holiday", "pre_open", "open", "after_close"}
    assert [i["code"] for i in body["indices"]] == ["TAIEX", "TPEX"]
    assert body["aiSummary"] == {"status": "failed"}
    assert body["degraded"] == {"news": False, "staleSources": []}
    assert [n["title"] for n in body["news"]] == ["測試新聞標題 A", "測試新聞標題 B"]
    assert body["announcements"]["total"] == 4
    assert body["announcements"]["items"][0]["path"].startswith("/stocks/")

    industry = body["industries"][0]
    assert set(industry) == {
        "code", "name", "changePct", "changePctValueWeighted", "valueShare", "valueVs5d", "upRatio", "topStocks",
    }
    assert len(industry["topStocks"]) <= 3

    lists = [body["attentionTop"], *body["rankings"].values(), *(i["topStocks"] for i in body["industries"])]
    for rows in lists:
        for row in rows:
            assert set(row) == STOCK_ROW_KEYS


def test_attention_parts_sum_to_total(api):
    rows = api.get("/api/market/overview").json()["attentionTop"]
    assert rows
    for row in rows:
        parts = row["attentionParts"]
        assert abs(parts["volume"] + parts["move"] - row["attention"]) <= 0.1


def test_etf_only_in_etf_tab(api):
    rankings = api.get("/api/market/overview").json()["rankings"]
    for key in ("gainers", "losers", "value", "volumeSurge"):
        assert all(not r["isEtf"] for r in rankings[key])
    assert "0050" not in [r["symbol"] for r in rankings["gainers"]]
    assert "0050" in [r["symbol"] for r in rankings["etf"]]


def test_overview_unknown_date_404(api):
    res = api.get("/api/market/overview?date=2026-01-02")
    assert res.status_code == 404
    assert res.json()["error"]["message"] == "查無該日資料"
    assert api.get("/api/market/overview?date=bad").status_code == 422


def test_overview_history_date_and_lru(built, api, monkeypatch):
    snap = read_json(built, snapshot_path("2026-11-30"))
    for day in ("2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27"):
        publish_snapshot(built, {**snap, "date": day}, make_latest=False)
    service = api.app.state.snapshots
    service.refresh()

    body = api.get("/api/market/overview?date=2026-11-27").json()
    assert body["asOf"] == "2026-11-27" and body["isLatest"] is False
    assert body["aiSummary"] == {"status": "pending"}

    for day in ("2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26"):
        assert api.get(f"/api/market/overview?date={day}").status_code == 200
    assert len(service._history) == svc.HISTORY_CACHE_SIZE
    assert "2026-11-27" not in service._history


def test_lazy_refresh_only_after_interval(built, settings):
    now = [0.0]
    service = svc.SnapshotService(built, clock=lambda: now[0])
    assert service.latest().date == "2026-11-30"

    snap = read_json(built, snapshot_path("2026-11-30"))
    publish_snapshot(built, {**snap, "date": "2026-12-01", "builtAt": "2026-12-01T18:05:00+08:00"})

    now[0] += svc.CHECK_INTERVAL_SECONDS - 1
    assert service.latest().date == "2026-11-30"  # 10 分鐘內不重新讀
    now[0] += 1
    assert service.latest().date == "2026-12-01"
    assert service.dates()[:2] == ["2026-12-01", "2026-11-30"]


def test_ai_summary_written_after_snapshot_is_picked_up(built):
    now = [0.0]
    service = svc.SnapshotService(built, clock=lambda: now[0])
    assert service.latest().ai is None or service.latest().ai.get("status") != "ready"

    write_json(built, ai_daily_path("2026-11-30"), {"status": "ready", "sections": [{"title": "整體", "text": "x"}]})
    now[0] += svc.CHECK_INTERVAL_SECONDS  # 同一份快照，只有 AI 解讀後來才寫入
    assert service.latest().ai["status"] == "ready"


def test_no_snapshot_returns_503(tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPSHOT_LOCAL_DIR", str(tmp_path))
    monkeypatch.setenv("SNAPSHOT_BUCKET", "")
    with TestClient(create_app()) as client:
        res = client.get("/api/market/overview")
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "DATA_NOT_READY"


def test_industry(api):
    body = api.get("/api/market/industries/24").json()
    assert body["industry"]["name"] == "半導體業"
    assert {r["symbol"] for r in body["items"]} >= {"2330", "2454", "6488"}
    pcts = [r["changePct"] for r in body["items"]]
    assert pcts == sorted(pcts, reverse=True)
    assert api.get("/api/market/industries/99").status_code == 404


def test_stock_list_for_search(api):
    res = api.get("/api/stocks")
    assert res.headers["cache-control"] == "public, max-age=3600"
    items = {i["symbol"]: i for i in res.json()}
    assert items["0050"]["isEtf"] is True
    assert items["2330"] == {
        "symbol": "2330", "name": "台積電", "market": "TSE", "industry": "24", "industryName": "半導體業", "isEtf": False,
    }


def test_stock_batch(api):
    body = api.get("/api/stocks?symbols=2330, 0050,9999,2330").json()
    assert [i["symbol"] for i in body["items"]] == ["2330", "0050"]
    assert body["notFound"] == ["9999"] and body["asOf"] == "2026-11-30"
    assert set(body["items"][0]) == STOCK_ROW_KEYS | {"matchedPresets"}


def test_stock_batch_limit(api):
    symbols = ",".join(str(1000 + i) for i in range(51))
    res = api.get(f"/api/stocks?symbols={symbols}")
    assert res.status_code == 422
    assert res.json()["error"]["message"] == "一次最多查詢 50 檔"


def test_stock_detail(api):
    body = api.get("/api/stocks/2330").json()
    assert body["symbol"] == "2330" and body["attentionLevel"]
    assert body["news"][0]["url"] == "https://tw.news.yahoo.com/test-a.html" and body["news"][0]["source"] == "Yahoo股市"
    assert {"ma20GapPct", "rsi14", "high52w", "pe", "revenueYoyPct", "matchedPresets", "announcements"} <= set(body)
    etf = api.get("/api/stocks/0050").json()
    assert etf["attention"] is None and etf["attentionLevel"] is None
    missing = api.get("/api/stocks/9999")
    assert missing.status_code == 404 and missing.json()["error"]["message"] == "查無此股票"


def test_stock_detail_quote_only_after_close(api, monkeypatch):
    """盤後才查富果的當天收盤；盤中沿用快照的收盤與資料日期（SPEC §3.5）。"""
    from datetime import datetime

    from app.core.timeutil import TAIPEI
    from app.routers import stocks as stock_router
    from app.services.fugle_rest import CandleService

    calls = []

    async def fetch(kind, symbol, params):
        calls.append(symbol)
        return {
            "data": [
                {"date": "2026-11-27", "open": 90, "high": 90, "low": 90, "close": 90, "volume": 1000},
                {"date": "2026-11-30", "open": 99, "high": 99, "low": 99, "close": 99, "volume": 1000},
            ]
        }

    api.app.state.candles = CandleService("key", fetch=fetch, clock=lambda: 0.0)

    monkeypatch.setattr(stock_router, "now_taipei", lambda: datetime(2026, 11, 30, 14, 0, tzinfo=TAIPEI))
    body = api.get("/api/stocks/2330").json()
    assert body["quote"] == {"date": "2026-11-30", "close": 99, "change": 9.0, "changePct": 10.0}
    assert body["asOf"] == "2026-11-30"

    monkeypatch.setattr(stock_router, "now_taipei", lambda: datetime(2026, 11, 30, 10, 0, tzinfo=TAIPEI))
    assert api.get("/api/stocks/2330").json()["quote"] is None
    assert calls == ["2330"]  # 盤中沒有再查富果


def test_dates_capped_at_60(built, api):
    write_json(built, INDEX, {"dates": [f"2026-01-{i:02d}" for i in range(1, 32)] * 3})
    api.app.state.snapshots.refresh()
    assert len(api.get("/api/market/dates").json()["dates"]) == 60


# ---------- M4：公告、K 線、即時 ----------


def test_announcement_detail(api):
    body = api.get("/api/stocks/4977/announcements/4977-20261130-091022").json()
    assert body["subject"] and body["description"].startswith("1.董事會決議日期")
    assert body["clause"] == "第14款" and body["occurredDate"] == "2026-11-30"
    assert body["path"] == "/stocks/4977/announcements/4977-20261130-091022"


@pytest.mark.parametrize(
    "path",
    [
        "/api/stocks/4977/announcements/4977-20200101-000000",
        "/api/stocks/2330/announcements/4977-20261130-091022",  # 代碼和 id 不一致
        "/api/stocks/4977/announcements/not-an-id",
    ],
)
def test_announcement_not_found(api, path):
    res = api.get(path)
    assert res.status_code == 404 and res.json()["error"]["message"] == "查無此公告"


class FakeCandles:
    def __init__(self):
        self.calls = []

    async def daily_quote(self, *_args, **_kwargs):
        return None

    async def candles(self, symbol, tf, start, end, *, snapshot_date, market_open, today=None, ip=None):
        self.calls.append((symbol, tf, start.isoformat(), end.isoformat(), snapshot_date, today))
        self.ips = [*getattr(self, "ips", []), ip]
        return [{"time": end.isoformat(), "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1}]


def test_candles_endpoint_defaults_and_validation(api):
    fake = FakeCandles()
    api.app.state.candles = fake
    body = api.get("/api/stocks/2330/candles?tf=D").json()
    assert body["tf"] == "D" and body["candles"] and fake.calls[0][4] == "2026-11-30"
    assert fake.ips[0] == "testclient"  # 路由把限流用的 IP 傳給 K 線服務
    from app.core.timeutil import now_taipei

    assert fake.calls[0][5] == now_taipei().date()  # 用台北日期決定「今天」的分 K 走 intraday
    assert api.get("/api/stocks/2330/candles?tf=D&from=2026-01-01&to=2026-03-01").json()["from"] == "2026-01-01"
    assert api.get("/api/stocks/2330/candles?tf=2").status_code == 422
    bad = api.get("/api/stocks/2330/candles?from=2026-03-01&to=2026-01-01")
    assert bad.status_code == 422 and bad.json()["error"]["message"] == "開始日期不能晚於結束日期"
    assert api.get("/api/stocks/9999/candles").status_code == 404


WS_ORIGIN = {"Origin": "http://localhost:5173"}


def _realtime_hub(api, **kwargs):
    from app.services.realtime import RealtimeHub

    options = {"max_subscriptions": 5, "is_valid_symbol": lambda s: s in {"2330", "2317", "2454"}, **kwargs}
    hub = RealtimeHub("key", **options)
    hub._ensure_running = lambda: None
    hub.state = "authenticated"
    api.app.state.realtime = hub
    return hub


def test_realtime_websocket_flow(api):
    hub = _realtime_hub(api, max_subscriptions=1, is_valid_symbol=lambda s: s in {"2330", "2317"})
    with api.websocket_connect("/ws/realtime", headers=WS_ORIGIN) as ws:
        assert ws.receive_json() == {"type": "status", "state": "authenticated"}
        ws.send_json({"action": "subscribe", "symbol": "9999"})
        assert ws.receive_json()["message"] == "查無此股票"
        ws.send_json({"action": "subscribe", "symbol": "../x"})
        assert ws.receive_json()["message"] == "股票代碼格式不正確"
        ws.send_json({"action": "subscribe", "symbol": "2330"})
        ws.send_json({"action": "subscribe", "symbol": "2317"})
        assert ws.receive_json() == {
            "type": "subscription_full",
            "symbol": "2317",
            "message": "即時訂閱已滿，已改用非即時資料",
        }
    assert hub.refs == {}  # 斷線後釋放


def test_realtime_rejects_missing_or_foreign_origin(api):
    hub = _realtime_hub(api)
    for headers in ({}, {"Origin": "https://evil.example"}):
        with api.websocket_connect("/ws/realtime", headers=headers) as ws:
            err = ws.receive_json()["error"]
            assert err["code"] == "FORBIDDEN_ORIGIN" and err["requestId"]
            with pytest.raises(WebSocketDisconnect) as closed:
                ws.receive_json()
            assert closed.value.code == 1008
    assert hub.clients == {}  # 被拒絕的連線不會註冊，也不會佔用任何名額


def test_realtime_connection_cap_per_ip(api, monkeypatch):
    from app.services import realtime as rt

    monkeypatch.setattr(rt, "MAX_CONNECTIONS_PER_IP", 1)
    hub = _realtime_hub(api)
    headers = {**WS_ORIGIN, "X-Forwarded-For": "1.1.1.1, 203.0.113.7"}  # 取最右邊一層代理附加的 IP
    with api.websocket_connect("/ws/realtime", headers=headers) as ws:
        assert ws.receive_json() == {"type": "status", "state": "authenticated"}
        assert hub.connections_from("203.0.113.7") == 1
        with api.websocket_connect("/ws/realtime", headers=headers) as second:
            assert second.receive_json()["error"]["code"] == "RATE_LIMITED"
            with pytest.raises(WebSocketDisconnect) as closed:
                second.receive_json()
            assert closed.value.code == 1013
        other = {**WS_ORIGIN, "X-Forwarded-For": "198.51.100.9"}
        with api.websocket_connect("/ws/realtime", headers=other) as third:  # 另一個 IP 不受影響
            assert third.receive_json() == {"type": "status", "state": "authenticated"}
    assert hub.connections_from("203.0.113.7") == 0


def test_realtime_symbol_caps_over_websocket(api):
    from app.services import realtime as rt

    hub = _realtime_hub(api)
    headers = {**WS_ORIGIN, "X-Forwarded-For": "203.0.113.7"}
    with api.websocket_connect("/ws/realtime", headers=headers) as ws:
        assert ws.receive_json() == {"type": "status", "state": "authenticated"}
        for symbol in ("2330", "2317"):
            ws.send_json({"action": "subscribe", "symbol": symbol})
        ws.send_json({"action": "subscribe", "symbol": "2454"})  # 同一條連線最多 2 檔
        assert ws.receive_json() == {
            "type": "subscription_full",
            "symbol": "2454",
            "message": rt.CONNECTION_FULL_MESSAGE,
        }
        with api.websocket_connect("/ws/realtime", headers=headers) as other:  # 同一個 IP 的另一條連線
            assert other.receive_json()["type"] == "status"
            other.send_json({"action": "subscribe", "symbol": "2330"})  # 已經被這個 IP 看著，不佔額外名額
            other.send_json({"action": "subscribe", "symbol": "2454"})
            assert other.receive_json() == {
                "type": "subscription_full",
                "symbol": "2454",
                "message": rt.IP_FULL_MESSAGE,
            }
    assert hub.refs == {}


# ---------- M5：選股器 ----------


def screen(api, **body):
    return api.post("/api/screener", json=body)


def test_screener_fields_and_presets(api):
    body = api.get("/api/screener/fields").json()
    fields = {f["field"]: f for f in body["fields"]}
    assert fields["volume_ratio_5d"]["ops"] == [">", ">=", "<", "<=", "==", "!="]
    assert fields["is_new_high_52w"] == {"field": "is_new_high_52w", "label": "52 週新高", "type": "boolean", "ops": ["==", "!="]}
    assert fields["value"]["unit"] == "億元"
    assert len(body["presets"]) == 6  # 「新聞升溫」已移除（ADR 0016）
    preset = body["presets"][0]
    assert set(preset) == {"id", "name", "tag", "description", "filter"}
    # filter 可以直接送給 POST /api/screener
    assert screen(api, **preset["filter"]).status_code == 200


def test_screener_new_high_results_all_satisfy_condition(api):
    """§3.3 驗收：套用「52 週新高」後，結果中每一檔都滿足 close >= high_52w。"""
    preset = next(p for p in api.get("/api/screener/fields").json()["presets"] if p["id"] == "new_high_52w")
    body = screen(api, **preset["filter"]).json()
    assert body["asOf"] == "2026-11-30" and body["items"]
    for item in body["items"]:
        assert item["metrics"]["is_new_high_52w"] is True
        assert "new_high_52w" in item["matchedPresets"]


def test_screener_excludes_etf_unless_included(api):
    without = screen(api, conditions=[], limit=200).json()
    assert without["items"] and not any(i["isEtf"] for i in without["items"])
    with_etf = screen(api, conditions=[], includeEtf=True, limit=200).json()
    assert any(i["symbol"] == "0050" for i in with_etf["items"])
    assert with_etf["total"] > without["total"]


def test_screener_market_industry_sort_limit(api):
    otc = screen(api, market=["OTC"], limit=200).json()
    assert otc["items"] and all(i["market"] == "OTC" for i in otc["items"])
    semi = screen(api, industry=["24"], sort={"field": "change_pct", "dir": "asc"}, limit=200).json()
    pcts = [i["changePct"] for i in semi["items"]]
    assert all(i["industry"] == "24" for i in semi["items"]) and pcts == sorted(pcts)
    one = screen(api, limit=1).json()
    assert len(one["items"]) == 1 and one["total"] > 1


def test_screener_units_and_metrics(api):
    body = screen(api, conditions=[{"field": "value", "op": ">", "value": 100}], limit=200).json()
    assert body["items"]
    for item in body["items"]:
        assert item["metrics"]["value"] > 100  # 億元
        assert item["metrics"]["value"] == pytest.approx(item["value"] / 1e8, rel=1e-3)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"conditions": [{"field": "nope", "op": ">", "value": 1}]}, "第 1 個條件的欄位不存在：nope"),
        ({"conditions": [{"field": "rsi14", "op": ">", "value": "30"}]}, "第 1 個條件：「RSI14」的值必須是數字"),
        ({"conditions": [{"field": "cross_above_ma60", "op": ">", "value": True}]}, "第 1 個條件：「突破季線（MA60）」不支援運算子 >"),
        ({"conditions": [{"field": "cross_above_ma60", "op": "==", "value": 1}]}, "第 1 個條件：「突破季線（MA60）」的值必須是「是」或「否」"),
        ({"conditions": [{"field": "rsi14", "op": ">", "value": 1}] * 11}, "條件最多 10 個"),
        ({"limit": 201}, "筆數上限必須介於 1 到 200"),
        ({"market": []}, "請至少選擇一個市場（上市或上櫃）"),
        ({"sort": {"field": "symbol", "dir": "desc"}}, "排序欄位不正確"),
    ],
)
def test_screener_validation_returns_chinese_422(api, body, message):
    res = screen(api, **body)
    assert res.status_code == 422
    assert res.json()["error"]["message"] == message


def test_screener_rejects_non_json(api):
    res = api.post("/api/screener", content=b"not json", headers={"content-type": "application/json"})
    assert res.status_code == 422 and res.json()["error"]["message"] == "篩選條件格式不正確"


def test_watchlist_preset_tags_match_screener_results(api):
    """§3.4 驗收：自選股的預設策略標籤和選股器的結果一致。"""
    presets = api.get("/api/screener/fields").json()["presets"]
    all_symbols = [s["symbol"] for s in api.get("/api/stocks").json() if not s["isEtf"]]
    batch = api.get(f"/api/stocks?symbols={','.join(all_symbols[:50])}").json()["items"]
    tags = {i["symbol"]: set(i["matchedPresets"]) for i in batch}
    checked = 0
    for preset in presets:
        hits = {i["symbol"] for i in screen(api, **preset["filter"]).json()["items"]}
        for symbol, matched in tags.items():
            assert (symbol in hits) == (preset["id"] in matched), (preset["id"], symbol)
            checked += 1
    assert checked > 0 and any(tags.values())


# ---------- SEO（§8.5） ----------


def test_robots(api):
    res = api.get("/robots.txt")
    assert res.headers["content-type"].startswith("text/plain")
    assert "Disallow: /watchlist" in res.text and "Sitemap: http://localhost:5173/sitemap.xml" in res.text


def test_sitemap_lists_pages_and_recent_announcements(api):
    res = api.get("/sitemap.xml")
    assert res.headers["content-type"] == "application/xml"
    body = res.text
    assert "<loc>http://localhost:5173/</loc>" in body and "<loc>http://localhost:5173/screener</loc>" in body
    assert "<loc>http://localhost:5173/stocks/2330</loc>" in body and "/stocks/0050<" in body
    assert "/stocks/4977/announcements/4977-20261130-091022" in body
    assert "/watchlist" not in body
    assert api.get("/sitemap.xml").text == body  # 同一份快照快取


def test_spa_fallback_does_not_swallow_seo_routes(api):
    assert api.get("/robots.txt").text.startswith("User-agent")


def test_historical_snapshot_with_legacy_news_does_not_500(built, api):
    from app.market.snapshots import snapshot_path

    snap = read_json(built, snapshot_path("2026-11-30"))
    snap["news"] = [{"newsId": 1, "title": "舊鉅亨", "publishAt": 1, "stocks": ["2330"]}, *snap["news"]]
    write_json(built, snapshot_path("2026-11-30"), snap)
    api.app.state.snapshots.refresh()
    res = api.get("/api/market/overview?date=2026-11-30")
    assert res.status_code == 200
    assert all("url" in n for n in res.json()["news"])


def test_peek_latest_never_reads_the_store(built):
    service = svc.SnapshotService(built, clock=lambda: 0.0)
    assert service.latest().date == "2026-11-30"
    reads = []
    original = built.read_bytes
    built.read_bytes = lambda path: (reads.append(path), original(path))[1]
    assert service.peek_latest().date == "2026-11-30"  # 給 event loop 用：不讀檔
    assert reads == []


def test_realtime_flood_disconnects_with_error(api):
    from app.routers.realtime import MAX_MESSAGES_PER_SECOND

    _realtime_hub(api)
    headers = {**WS_ORIGIN, "X-Forwarded-For": "203.0.113.50"}
    with api.websocket_connect("/ws/realtime", headers=headers) as ws:
        assert ws.receive_json() == {"type": "status", "state": "authenticated"}
        for _ in range(MAX_MESSAGES_PER_SECOND + 1):  # 一秒內超過上限，不回應的訊息
            ws.send_json({"action": "noop", "symbol": "2330"})
        err = ws.receive_json()["error"]
        assert err["code"] == "RATE_LIMITED"
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 1008


def test_holidays_read_for_async_routes_runs_off_the_event_loop(api, monkeypatch):
    """async 路由取得假日時可能讀檔（每 10 分鐘），必須在執行緒做，不能卡住 event loop（修正前：在 loop 上讀）。"""
    import asyncio

    from app.services import snapshots as svc_mod

    on_loop = []
    original = svc_mod.SnapshotService.holidays.fget

    def spy(self):
        try:
            asyncio.get_running_loop()
            on_loop.append(True)  # 在 event loop 的執行緒上
        except RuntimeError:
            on_loop.append(False)  # 在工作執行緒上
        return original(self)

    monkeypatch.setattr(svc_mod.SnapshotService, "holidays", property(spy))
    api.app.state.candles = FakeCandles()
    assert api.get("/api/stocks/2330").status_code == 200
    assert api.get("/api/stocks/2330/candles?tf=D").status_code == 200
    assert on_loop == [False, False]


def test_announcement_lookup_is_rate_limited_per_ip(api, monkeypatch):
    """公告查無也會讀 GCS，所以每個 IP 有次數上限，超過回 429（統一錯誤格式）。"""
    from app.routers import stocks as stock_router
    from app.services.fugle_rest import IpBudget

    monkeypatch.setattr(stock_router, "_announcement_budget", IpBudget(2))
    path = "/api/stocks/2330/announcements/2330-20261216-090000"
    assert api.get(path).status_code == 404
    assert api.get(path).status_code == 404
    limited = api.get(path)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"
    assert "Retry-After" in limited.headers
