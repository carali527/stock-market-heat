"""Yahoo 股市盤中排行（SPEC §5.4）。收到請求時才抓，快取 60 秒；只用在首頁的「盤中熱門」。

頁面把排行資料內嵌成 JSON（每一列是含 `symbol`、`symbolName`、`price`、`changePercent`、`rank` 的物件），
直接解析 JSON，不依賴 HTML 的 class 名稱。
"""

import json
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

import httpx2 as httpx

from app.core.errors import ApiError
from app.core.timeutil import TAIPEI
from app.market.normalize import clean_number

PAGES = {
    "volume": "https://tw.stock.yahoo.com/rank/volume?exchange=TAI",
    "change-up": "https://tw.stock.yahoo.com/rank/change-up?exchange=TAI",
}
CACHE_SECONDS = 60
MAX_ITEMS = 30
USER_AGENT = "Mozilla/5.0 (compatible; stock-market-heat/0.1)"

_ROW_START = re.compile(r'\{"change":')


def parse_rank_page(html: str) -> list[dict[str, Any]]:
    decoder = json.JSONDecoder()
    rows: dict[str, dict[str, Any]] = {}
    for match in _ROW_START.finditer(html):
        try:
            obj, _ = decoder.raw_decode(html, match.start())
        except ValueError:
            continue
        symbol = str(obj.get("symbol") or "")
        if not symbol.endswith(".TW") or "rank" not in obj or symbol in rows:
            continue
        rows[symbol] = {
            "symbol": symbol.removesuffix(".TW"),
            "name": str(obj.get("symbolName") or obj.get("name") or "").strip(),
            "price": clean_number(obj.get("price")),
            "changePct": clean_number(str(obj.get("changePercent") or "").replace("%", "")),
            "rank": int(clean_number(obj.get("rank")) or 0),
        }
    items = sorted(rows.values(), key=lambda r: r["rank"])[:MAX_ITEMS]
    if not items:
        raise ValueError("Yahoo 排行頁找不到資料，頁面結構可能已改變")
    return [{k: r[k] for k in ("symbol", "name", "price", "changePct")} for r in items]


def fetch_page(url: str) -> str:
    res = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=15, follow_redirects=True)
    res.raise_for_status()
    return res.text


def _unavailable() -> ApiError:
    return ApiError(502, "UPSTREAM_ERROR", "盤中熱門暫時無法取得，請稍後再試")


class YahooRankings:
    def __init__(self, fetch: Callable[[str], str] = fetch_page, clock: Callable[[], float] = time.monotonic) -> None:
        self._fetch = fetch
        self._clock = clock
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()
        self._fetch_locks = {kind: threading.Lock() for kind in PAGES}  # 每種排行同一時間只讓一個請求去爬
        self._failed_at: dict[str, float] = {}  # 抓失敗的時間：一段時間內不再重試，等鎖的請求直接拿到錯誤

    def _cached(self, kind: str) -> dict[str, Any] | None:
        with self._lock:
            cached = self._cache.get(kind)
            if cached and self._clock() - cached[0] < CACHE_SECONDS:
                return cached[1]
        return None

    def get(self, kind: str) -> dict[str, Any]:
        body = self._cached(kind)
        if body is not None:
            return body
        with self._fetch_locks[kind]:
            body = self._cached(kind)  # 等鎖的期間，前一個請求可能已經抓好了
            if body is not None:
                return body
            if self._clock() - self._failed_at.get(kind, float("-inf")) < CACHE_SECONDS:
                raise _unavailable()
            url = PAGES[kind]
            try:
                items = parse_rank_page(self._fetch(url))
            except Exception as exc:
                self._failed_at[kind] = self._clock()
                raise _unavailable() from exc
            body = {"items": items, "sourceUrl": url, "fetchedAt": datetime.now(TAIPEI).isoformat(timespec="seconds")}
            with self._lock:
                self._cache[kind] = (self._clock(), body)
            return body
