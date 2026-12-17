"""探測證交所與櫃買的更新時間（app/market/jobs/exchange_probe.py）。

一般的 pytest 不連網。連到正式 API 的測試要設定 EXCHANGE_LIVE=1：

    cd backend && EXCHANGE_LIVE=1 .venv/bin/python -m pytest tests/test_exchange_update_live.py -s
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest

from app.core.timeutil import TAIPEI
from app.market import normalize as nz
from app.market.jobs.exchange_probe import last_modified_taipei, probe_source, run_probe
from app.market.sources.http import make_client

FIXTURES = Path(__file__).parent / "fixtures" / "exchange"
LAST_MODIFIED = "Fri, 11 Dec 2026 21:20:44 GMT"  # 實測樣本，即台北 2026-12-12 05:20:44


def fixture_rows(name: str) -> list[dict[str, Any]]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def mock_client(handler) -> httpx.Client:
    return make_client(httpx.MockTransport(handler))


def test_last_modified_converts_to_taipei():
    assert last_modified_taipei(LAST_MODIFIED) == datetime(2026, 12, 12, 5, 20, 44, tzinfo=TAIPEI)


def test_probe_source_reads_data_date_and_last_modified():
    rows = fixture_rows("twse_day")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=rows, headers={"Last-Modified": LAST_MODIFIED})

    with mock_client(handler) as client:
        got = probe_source(client, "twse_day")
    assert got == {"dataDate": nz.data_date(rows).isoformat(), "lastModified": "2026-12-12T05:20:44+08:00"}


def test_probe_source_without_last_modified_header():
    rows = fixture_rows("twse_day")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=rows)

    with mock_client(handler) as client:
        got = probe_source(client, "twse_day")
    assert got["lastModified"] is None


def test_run_probe_keeps_other_source_when_one_fails():
    tpex = fixture_rows("tpex_day")

    def handler(request: httpx.Request) -> httpx.Response:
        if "STOCK_DAY_ALL" in str(request.url):
            return httpx.Response(500)
        return httpx.Response(200, json=tpex, headers={"Last-Modified": LAST_MODIFIED})

    with mock_client(handler) as client:
        summary = run_probe(client)
    assert "error" in summary["sources"]["twse_day"]
    assert summary["sources"]["tpex_day"]["dataDate"] == nz.data_date(tpex).isoformat()


@pytest.mark.skipif(os.getenv("EXCHANGE_LIVE") != "1", reason="連到證交所與櫃買的正式 API；設定 EXCHANGE_LIVE=1 才執行")
def test_print_exchange_update_time():
    with make_client() as client:
        summary = run_probe(client)
    print(f"抓取時間：{summary['checkedAt']}")
    for source, got in summary["sources"].items():
        print(f"{source}：{got}")
        assert "error" not in got, f"{source} 抓取失敗：{got}"
        assert got["lastModified"], f"{source} 的回應沒有 Last-Modified 標頭"
