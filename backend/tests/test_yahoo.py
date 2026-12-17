from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services import yahoo

PAGE = (Path(__file__).parent / "fixtures" / "yahoo" / "change-up.html").read_text(encoding="utf-8")


def test_parse_rank_page_reads_embedded_json():
    items = yahoo.parse_rank_page(PAGE)
    assert items[0] == {"symbol": "1623", "name": "大東電", "price": 148.5, "changePct": 10.0}
    assert [i["symbol"] for i in items] == ["1623", "1802", "2367"]


def test_parse_rank_page_fails_when_structure_changes():
    with pytest.raises(ValueError):
        yahoo.parse_rank_page("<html><a href='/quote/2330.TW'>台積電</a></html>")


def test_cache_60_seconds():
    calls, now = [], [0.0]

    def fetch(url):
        calls.append(url)
        return PAGE

    rankings = yahoo.YahooRankings(fetch=fetch, clock=lambda: now[0])
    first = rankings.get("change-up")
    now[0] += 59
    assert rankings.get("change-up") is first and len(calls) == 1
    now[0] += 1
    rankings.get("change-up")
    assert len(calls) == 2
    assert first["sourceUrl"] == yahoo.PAGES["change-up"] and first["fetchedAt"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPSHOT_LOCAL_DIR", str(tmp_path))
    monkeypatch.setenv("SNAPSHOT_BUCKET", "")
    return TestClient(create_app())


def test_endpoint_ok(client):
    client.app.state.yahoo = yahoo.YahooRankings(fetch=lambda _url: PAGE)
    body = client.get("/api/rankings/yahoo?type=change-up").json()
    assert body["items"][0]["symbol"] == "1623"


def test_endpoint_upstream_failure_returns_502(client):
    def broken(_url):
        raise TimeoutError

    client.app.state.yahoo = yahoo.YahooRankings(fetch=broken)
    res = client.get("/api/rankings/yahoo")
    assert res.status_code == 502
    assert res.json()["error"] == {
        "code": "UPSTREAM_ERROR",
        "message": "盤中熱門暫時無法取得，請稍後再試",
        "requestId": res.headers["x-request-id"],
    }


def test_endpoint_rejects_unknown_type(client):
    assert client.get("/api/rankings/yahoo?type=hack").status_code == 422


def test_concurrent_requests_after_expiry_scrape_once():
    import threading
    import time

    calls = []

    def fetch(url):
        calls.append(url)
        time.sleep(0.1)  # 讓多個執行緒真的同時進來
        return PAGE

    rankings = yahoo.YahooRankings(fetch=fetch)
    results = []
    threads = [threading.Thread(target=lambda: results.append(rankings.get("change-up"))) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1 and len(results) == 5


def test_failed_fetch_is_not_retried_by_waiting_requests():
    """Yahoo 逾時時，排隊的請求不能一個接一個再去爬：失敗後 60 秒內直接回錯。"""
    import threading
    import time

    calls = []

    def fetch(url):
        calls.append(url)
        time.sleep(0.1)
        raise RuntimeError("timeout")

    now = [1000.0]
    rankings = yahoo.YahooRankings(fetch=fetch, clock=lambda: now[0])
    errors = []

    def hit():
        try:
            rankings.get("volume")
        except yahoo.ApiError as exc:
            errors.append(exc.status_code)

    threads = [threading.Thread(target=hit) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1 and errors == [502] * 5

    now[0] += yahoo.CACHE_SECONDS
    with pytest.raises(yahoo.ApiError):
        rankings.get("volume")
    assert len(calls) == 2  # 過了 60 秒才再試
