"""探測證交所與櫃買每日資料的 Last-Modified（排程每 30 分鐘跑一次，只用來量更新時間）。

    python -m app.market.jobs.exchange_probe

每次執行印一行 JSON：每個來源的資料日期（回應內容）與 Last-Modified（回應標頭，台北時間）。
Last-Modified 是檔案最後一次寫入的時間。資料日期從前一個交易日變成當天的那次，就是更新時間。
"""

import json
import sys
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx2 as httpx

from app.core.timeutil import TAIPEI, now_taipei
from app.market import normalize as nz
from app.market.sources import exchange
from app.market.sources.http import make_client

PROBED = ("twse_day", "tpex_day")  # 證交所 STOCK_DAY_ALL、櫃買日收盤行情


def last_modified_taipei(value: str) -> datetime:
    """HTTP 的 Last-Modified（GMT）換成台北時間。"""
    return parsedate_to_datetime(value).astimezone(TAIPEI)


def probe_source(client: httpx.Client, source: str) -> dict[str, Any]:
    res = client.get(exchange.SOURCES[source])
    res.raise_for_status()
    last_modified = res.headers.get("last-modified")
    return {
        "dataDate": nz.data_date(res.json()).isoformat(),
        "lastModified": last_modified_taipei(last_modified).isoformat() if last_modified else None,
    }


def run_probe(client: httpx.Client) -> dict[str, Any]:
    sources: dict[str, Any] = {}
    for source in PROBED:
        try:
            sources[source] = probe_source(client, source)
        except Exception as exc:  # 一個來源失敗時，其他來源照常記錄
            sources[source] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
    return {
        "stage": "exchange_probe",
        "checkedAt": now_taipei().isoformat(timespec="seconds"),
        "sources": sources,
    }


def main() -> int:
    with make_client() as client:
        summary = run_probe(client)
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if any("error" in s for s in summary["sources"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())
