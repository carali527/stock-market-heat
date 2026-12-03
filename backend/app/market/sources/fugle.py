"""富果歷史 K 線（SPEC §5.2）。目前只給 backfill Job 用；金鑰只在後端。

免費方案：REST 每分鐘 60 次、單次區間必須小於 1 年。回補時每 1.1 秒最多 1 次請求（SPEC §11.1）。
"""

import time
from datetime import date
from typing import Any

import httpx2 as httpx

from app.market.sources.http import get_json

BASE = "https://api.fugle.tw/marketdata/v1.0/stock"
FIELDS = "open,high,low,close,volume,turnover,change"
MAX_RANGE_DAYS = 364


class Pacer:
    """兩次呼叫之間至少間隔 interval 秒。"""

    def __init__(self, interval: float, clock=time.monotonic, sleep=time.sleep) -> None:
        self.interval = interval
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        if self._last is not None:
            remaining = self.interval - (self._clock() - self._last)
            if remaining > 0:
                self._sleep(remaining)
        self._last = self._clock()


def fetch_daily_candles(
    client: httpx.Client, api_key: str, symbol: str, start: date, end: date
) -> list[dict[str, Any]]:
    if (end - start).days > MAX_RANGE_DAYS:
        raise ValueError("富果單次查詢區間必須小於 1 年")
    body = get_json(
        client,
        f"{BASE}/historical/candles/{symbol}",
        params={"from": start.isoformat(), "to": end.isoformat(), "timeframe": "D", "fields": FIELDS},
        headers={"X-API-KEY": api_key},
    )
    return list((body or {}).get("data") or [])
