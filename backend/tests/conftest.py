"""共用 fixture：錄製下來的交易所／鉅亨回應（tests/fixtures/exchange，2026-11-30 收盤）。"""

import json
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.timeutil import TAIPEI
from app.main import create_app
from app.market.jobs.daily import run_daily
from app.market import normalize as nz
from app.market.snapshots import daily_path, news_path
from app.market.sources import exchange
from app.market.sources.http import make_client
from app.market.store import LocalStore, write_json

FIXTURES = Path(__file__).parent / "fixtures" / "exchange"
DATA_DATE = date(2026, 11, 30)
HISTORY_DAYS = 65


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def raw_sources() -> dict[str, Any]:
    return {name: load_fixture(name) for name in exchange.SOURCES}


def fake_news(day: date) -> list[dict[str, Any]]:
    """錄製的鉅亨 item，再加上兩則有標記 2330 的新聞（錄製當下的列表剛好沒有）。"""
    items = load_fixture("cnyes")["items"]["data"]
    base = int(datetime.combine(day, time(15), TAIPEI).timestamp())
    extra = [
        {"newsId": 9000001, "title": "台積電法說會前夕成交放大", "publishAt": base + 60, "stock": ["2330", "2454"]},
        {"newsId": 9000002, "title": "台積電先進封裝產能擴充", "publishAt": base, "stock": ["2330"]},
    ]
    return extra + items


def transport(fail: dict[str, int] | None = None) -> httpx.MockTransport:
    """依 URL 回傳 fixture；fail 指定要失敗的 source 與 HTTP 狀態碼。"""
    fail = fail or {}
    by_url = {url: name for name, url in exchange.SOURCES.items()}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url).split("?")[0]
        name = by_url.get(url)
        if name is None:
            return httpx.Response(404)
        if name in fail:
            return httpx.Response(fail[name])
        return httpx.Response(200, json=load_fixture(name))

    return httpx.MockTransport(handler)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        fugle_api_key="test-key",
        gemini_api_key="",
        gemini_model="",
        snapshot_bucket="",
        snapshot_local_dir=tmp_path / "data",
        attention_weights=(0.4, 0.4, 0.2),
    )


@pytest.fixture
def store(settings) -> LocalStore:
    return LocalStore(settings.snapshot_local_dir)


@pytest.fixture
def client_factory():
    clients = []

    def make(fail: dict[str, int] | None = None) -> httpx.Client:
        c = make_client(transport(fail))
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.close()


def previous_weekdays(end: date, n: int) -> list[date]:
    out, d = [], end
    while len(out) < n:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            out.append(d)
    return sorted(out)


def seed_history(store: LocalStore, end: date = DATA_DATE, days: int = HISTORY_DAYS) -> list[date]:
    """在 end 之前放入 days 個交易日的合成日資料：價格平穩、量約為今日的一半。"""
    raw = raw_sources()
    today = {**nz.parse_twse_day(raw["twse_day"]), **nz.parse_tpex_day(raw["tpex_day"])}
    industries = {**nz.parse_twse_company(raw["twse_co"]), **nz.parse_tpex_company(raw["tpex_co"])}
    dates = previous_weekdays(end, days)
    for i, d in enumerate(dates):
        rows = []
        for code, r in sorted(today.items()):
            if r["close"] is None:
                continue
            close = round(r["close"] * (0.9 + 0.002 * (i % 5)), 2)
            change = round(close * (0.005 if i % 2 else -0.005), 2)
            rows.append(
                {
                    **r,
                    "open": close,
                    "high": round(close * 1.01, 2),
                    "low": round(close * 0.99, 2),
                    "close": close,
                    "change": change,
                    "change_pct": nz.change_pct(close, change),
                    "volume": int((r["volume"] or 0) * 0.5 * (1 + 0.05 * (i % 3))),
                    "value": int((r["value"] or 0) * 0.5),
                    "industry": "00" if r["is_etf"] else industries.get(code),
                    "pe": 10.0,
                    "dividend_yield": 3.0,
                    "pb": 1.0,
                    "revenue_yoy_pct": 5.0,
                    "revenue_month": "2026-09",
                    "news_count": i % 2,
                    "announcement_count": 0,
                }
            )
        write_json(store, daily_path(d.isoformat()), rows)
        write_json(store, news_path(d.isoformat()), [])
    return dates


# ---------- API 測試共用：在 LocalStore 上跑一次 daily，再建立 app ----------


@pytest.fixture
def built(store, settings, client_factory, monkeypatch):
    seed_history(store)
    run_daily(
        store,
        client=client_factory(),
        settings=settings,
        now=datetime(2026, 11, 30, 18, 0, tzinfo=TAIPEI),
        fetch_news=lambda _c, day: fake_news(day),
    )
    monkeypatch.setenv("SNAPSHOT_LOCAL_DIR", str(settings.snapshot_local_dir))
    monkeypatch.setenv("SNAPSHOT_BUCKET", "")
    return store


@pytest.fixture
def api(built):
    with TestClient(create_app()) as client:
        yield client
