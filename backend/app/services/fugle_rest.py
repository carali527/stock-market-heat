"""富果 K 線 REST 代理（SPEC §8.1 candles、§11.1）。

- 只提供 K 線與盤後收盤兩個用途，不是萬用代理。
- 全站共用 token bucket：每分鐘 55 次。用完時回 429 與 Retry-After。
- 快取：日／週／月 K 的 key 含快照日期；區間包含今天時只快取 60 秒，全在過去時最多 24 小時；分 K 盤中快取 30 秒、其他時間 10 分鐘（ADR 0018）。
- 區間超過 1 年時分段查詢再合併（富果單次必須小於 1 年）。
- 成交量一律換算成股數：富果日／週／月 K 是股，分 K 是張（實測）。
- 富果的歷史分 K 要等收盤後一段時間才會包含當天（12/02 14:22 實測查當天回 404），
  所以分 K 區間包含今天時，今天的部分改用 `/intraday/candles`，之前的日期才走歷史端點。
- 富果查無資料時回 404（例如休市日），當成沒有資料，不是上游錯誤。
"""

import asyncio
import logging
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import Any

import httpx2 as httpx

from app.core.errors import ApiError
from app.core.timeutil import TAIPEI

log = logging.getLogger(__name__)

ENDPOINTS = {
    "historical": "https://api.fugle.tw/marketdata/v1.0/stock/historical/candles",
    "intraday": "https://api.fugle.tw/marketdata/v1.0/stock/intraday/candles",
}
DAILY_TF = ("D", "W", "M")
MINUTE_TF = ("1", "5", "15", "30", "60")
TIMEFRAMES = DAILY_TF + MINUTE_TF
MAX_CHUNK_DAYS = 364
MAX_MINUTE_RANGE_DAYS = 31
# 日／週／月 K 的查詢區間上限（約 6 年，比 UI 最長的 3 年預設區間寬，留一點餘裕）：區間越長，一次請求扣掉的富果額度越多（SPEC §8.1）
MAX_DAILY_RANGE_DAYS = 2191
RATE_PER_MINUTE = 55
# 每個 IP 每分鐘最多幾次「真的打到富果」的呼叫；快取命中不算（SPEC §11.1、ADR 0019）
IP_CALLS_PER_MINUTE = 10
IP_BUDGET_MAX_KEYS = 5000  # 記憶體中最多保留幾個 IP 的計數，超過時淘汰最久沒用的
MINUTE_CACHE_OPEN_SECONDS = 30
MINUTE_CACHE_CLOSED_SECONDS = 600
# 日／週／月 K：區間包含今天時，今天那一根盤後才會併入，只快取一分鐘；區間全在過去時快取到快照更新，這裡只是上限（ADR 0018）
DAILY_CACHE_LIVE_SECONDS = 60
DAILY_CACHE_PAST_SECONDS = 24 * 3600
CACHE_SIZE = 300
# 盤後當天收盤（SPEC §3.5、ADR 0017）
QUOTE_HIT_SECONDS = 24 * 3600  # 當天收盤已併入：整天不再查（快取的 key 含日期，隔天自動失效）
QUOTE_MISS_SECONDS = 60  # 富果還沒併入當天的日 K，或查詢失敗：過一分鐘再查
QUOTE_RESERVE = 10  # token bucket 剩下這麼少時不查，留給 K 線與 AI
QUOTE_LOOKBACK_DAYS = 14  # 往前找前一個交易日的收盤，用來算漲跌（跨週末與連假也夠）
QUOTE_CACHE_SIZE = 2000

# (端點種類 historical|intraday, 股票代碼, 查詢參數) -> 富果回應
Fetch = Callable[[str, str, dict[str, str]], Awaitable[dict[str, Any]]]


class TokenBucket:
    def __init__(self, rate_per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.capacity = float(rate_per_minute)
        self.tokens = float(rate_per_minute)
        self.rate = rate_per_minute / 60.0
        self._clock = clock
        self._last = clock()

    def _refill(self) -> None:
        now = self._clock()
        self.tokens = min(self.capacity, self.tokens + (now - self._last) * self.rate)
        self._last = now

    def try_take(self, n: int = 1) -> float:
        """拿得到回傳 0；拿不到回傳要等幾秒。"""
        self._refill()
        if self.tokens >= n:
            self.tokens -= n
            return 0.0
        return (n - self.tokens) / self.rate

    def available(self) -> float:
        self._refill()
        return self.tokens


class IpBudget:
    """每個 IP 各自的 token bucket（SPEC §11.1）。一個 IP 最多只能用掉全站額度的一部分，其他人不會被它擠光。"""

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.per_minute = per_minute
        self._clock = clock
        self._buckets: OrderedDict[str, TokenBucket] = OrderedDict()
        self._lock = threading.Lock()  # 同步路由會在多條執行緒裡呼叫

    def try_take(self, ip: str, n: int) -> float:
        """拿得到回傳 0；拿不到回傳要等幾秒。"""
        with self._lock:
            bucket = self._buckets.get(ip)
            if bucket is None:
                bucket = TokenBucket(self.per_minute, self._clock)
                self._buckets[ip] = bucket
                while len(self._buckets) > IP_BUDGET_MAX_KEYS:
                    self._buckets.popitem(last=False)
            else:
                self._buckets.move_to_end(ip)
            return bucket.try_take(n)


def default_range(tf: str, latest: date) -> tuple[date, date]:
    """SPEC §3.5：日 K 約 6 個月、分 K 為當日；週 K 2 年、月 K 3 年（省略 from／to 時的 API 預設）。"""
    if tf in MINUTE_TF:
        return latest, latest
    days = {"D": 183, "W": 730, "M": 1096}[tf]
    return latest - timedelta(days=days), latest


def chunks(start: date, end: date) -> list[tuple[date, date]]:
    out = []
    cursor = start
    while cursor <= end:
        chunk_end = min(end, cursor + timedelta(days=MAX_CHUNK_DAYS - 1))
        out.append((cursor, chunk_end))
        cursor = chunk_end + timedelta(days=1)
    return out


def normalize(rows: list[dict[str, Any]], tf: str) -> list[dict[str, Any]]:
    factor = 1000 if tf in MINUTE_TF else 1
    seen: dict[str, dict[str, Any]] = {}
    for r in rows:
        seen[r["date"]] = {
            "time": r["date"],
            "open": r.get("open"),
            "high": r.get("high"),
            "low": r.get("low"),
            "close": r.get("close"),
            "volume": None if r.get("volume") is None else int(r["volume"] * factor),
        }
    return [seen[k] for k in sorted(seen)]


def today_quote(bars: list[dict[str, Any]], today: date) -> dict[str, Any] | None:
    """正規化後的日 K 裡取出 today 那一根的收盤與漲跌；漲跌用前一個有收盤價的交易日計算。"""
    day = today.isoformat()
    todays = [b for b in bars if b["time"] == day and b["close"] is not None]
    if not todays:
        return None
    close = todays[0]["close"]
    prev = [b for b in bars if b["time"] < day and b["close"] is not None]
    if not prev or not prev[-1]["close"]:
        return {"date": day, "close": close, "change": None, "changePct": None}
    prev_close = prev[-1]["close"]
    change = round(close - prev_close, 2)
    return {"date": day, "close": close, "change": change, "changePct": round(change / prev_close * 100, 2)}


class CandleService:
    def __init__(
        self,
        api_key: str,
        fetch: Fetch | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.api_key = api_key
        self._fetch = fetch or self._http_fetch
        self._clock = clock
        self.bucket = TokenBucket(RATE_PER_MINUTE, clock)
        self.ip_budget = IpBudget(IP_CALLS_PER_MINUTE, clock)
        self._client = httpx.AsyncClient(timeout=20)
        self._cache: OrderedDict[tuple, tuple[float, list[dict[str, Any]]]] = OrderedDict()
        self._inflight: dict[tuple, asyncio.Future] = {}
        self._quote_cache: OrderedDict[tuple[str, str], tuple[float, dict[str, Any] | None]] = OrderedDict()
        self._quote_inflight: dict[tuple[str, str], asyncio.Future] = {}

    async def _http_fetch(self, kind: str, symbol: str, params: dict[str, str]) -> dict[str, Any]:
        res = await self._client.get(f"{ENDPOINTS[kind]}/{symbol}", params=params, headers={"X-API-KEY": self.api_key})
        if res.status_code == 404:  # 查無資料（例如休市日、當天還沒併入歷史資料）
            return {"data": []}
        if res.status_code == 429:
            raise ApiError(429, "RATE_LIMITED", "K 線查詢次數已達上限，請稍後再試", {"Retry-After": "60"})
        if res.status_code >= 400:
            raise ApiError(502, "UPSTREAM_ERROR", "K 線資料暫時無法取得，請稍後再試")
        try:
            return res.json()
        except ValueError as exc:  # 200 但不是 JSON（例如維護頁）
            raise ApiError(502, "UPSTREAM_ERROR", "K 線資料暫時無法取得，請稍後再試") from exc

    def _cache_get(self, key: tuple) -> list[dict[str, Any]] | None:
        hit = self._cache.get(key)
        if hit is None:
            return None
        expires, rows = hit
        if self._clock() >= expires:
            self._cache.pop(key, None)
            return None
        self._cache.move_to_end(key)
        return rows

    def _cache_put(self, key: tuple, rows: list[dict[str, Any]], ttl: float) -> None:
        self._cache[key] = (self._clock() + ttl, rows)
        self._cache.move_to_end(key)
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)

    async def daily_quote(self, symbol: str, today: date) -> dict[str, Any] | None:
        """盤後的當天收盤與漲跌（SPEC §3.5、ADR 0017）：富果日 K 裡今天那一根。

        回傳 None：沒有 API key、富果還沒併入今天的日 K、配額快用完、上游失敗。
        呼叫端沿用快照，不因此報錯。
        """
        if not self.api_key:
            return None
        key = (symbol, today.isoformat())
        hit = self._quote_cache.get(key)
        if hit is not None:
            if self._clock() < hit[0]:
                return hit[1]
            self._quote_cache.pop(key, None)
        pending = self._quote_inflight.get(key)
        if pending is not None:  # 同一檔、同一天的查詢正在進行，共用結果（SPEC §11.1：突發流量不重複打富果）
            try:
                return await asyncio.shield(pending)
            except asyncio.CancelledError:
                if not pending.cancelled():  # 是自己被取消
                    raise
                return None  # 負責查詢的請求被取消：盤後收盤價是附加資訊，沿用快照
        if self.bucket.available() <= QUOTE_RESERVE:
            return None
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self._quote_inflight[key] = future
        try:
            self.bucket.try_take(1)
            try:
                body = await self._fetch(
                    "historical",
                    symbol,
                    {
                        "timeframe": "D",
                        "from": (today - timedelta(days=QUOTE_LOOKBACK_DAYS)).isoformat(),
                        "to": today.isoformat(),
                    },
                )
                quote = today_quote(normalize(body.get("data") or [], "D"), today)
                ttl = QUOTE_HIT_SECONDS if quote else QUOTE_MISS_SECONDS
            except Exception as exc:  # 盤後收盤價是附加資訊，失敗時退回快照
                log.warning("盤後收盤價查詢失敗 %s：%s", symbol, exc)
                quote, ttl = None, QUOTE_MISS_SECONDS
            self._quote_cache[key] = (self._clock() + ttl, quote)
            self._quote_cache.move_to_end(key)
            while len(self._quote_cache) > QUOTE_CACHE_SIZE:
                self._quote_cache.popitem(last=False)
            future.set_result(quote)
            return quote
        finally:
            self._quote_inflight.pop(key, None)
            future.cancel()  # 還沒完成就是被取消：通知等待者；已完成時沒有作用

    async def candles(
        self,
        symbol: str,
        tf: str,
        start: date,
        end: date,
        *,
        snapshot_date: str,
        market_open: bool,
        today: date | None = None,
        ip: str | None = None,
    ) -> list[dict[str, Any]]:
        if not self.api_key:
            raise ApiError(503, "SERVICE_UNAVAILABLE", "K 線服務尚未設定，請稍後再試")
        if tf in MINUTE_TF and (end - start).days >= MAX_MINUTE_RANGE_DAYS:
            raise ApiError(422, "VALIDATION_ERROR", f"分 K 查詢區間最多 {MAX_MINUTE_RANGE_DAYS} 天")
        if tf in DAILY_TF and (end - start).days > MAX_DAILY_RANGE_DAYS:
            raise ApiError(422, "VALIDATION_ERROR", "日、週、月 K 查詢區間最多 6 年")

        today = today or datetime.now(TAIPEI).date()
        minute = tf in MINUTE_TF
        # 日／週／月 K 的快取跟著快照日期失效；分 K 跟著「今天」
        key = (symbol, tf, start.isoformat(), end.isoformat(), today.isoformat() if minute else snapshot_date)
        cached = self._cache_get(key)
        if cached is not None:
            return cached
        if key in self._inflight:  # 同一個查詢正在進行，共用結果
            shared = self._inflight[key]
            try:
                return await asyncio.shield(shared)
            except asyncio.CancelledError:
                if not shared.cancelled():  # 是自己被取消，不是共用的查詢
                    raise
                # 負責查詢的那個請求被取消了：自己重新查（這次會真的去抓，所以照常扣額度）
                return await self.candles(
                    symbol, tf, start, end, snapshot_date=snapshot_date, market_open=market_open, today=today, ip=ip
                )

        requests: list[tuple[str, dict[str, str]]] = []
        if minute and start <= today <= end:
            # 今天的分 K 從 intraday 拿；之前的日期走歷史端點
            history_end = today - timedelta(days=1)
            if start <= history_end:
                requests += [
                    ("historical", {"timeframe": tf, "from": s.isoformat(), "to": e.isoformat()})
                    for s, e in chunks(start, history_end)
                ]
            requests.append(("intraday", {"timeframe": tf}))
        else:
            requests = [
                ("historical", {"timeframe": tf, "from": s.isoformat(), "to": e.isoformat()})
                for s, e in chunks(start, end)
            ]

        # 先檢查每個 IP 的額度，再檢查全站額度：被 IP 擋下的請求不會用掉全站的額度
        if ip is not None:
            wait = self.ip_budget.try_take(ip, len(requests))
            if wait:
                raise ApiError(
                    429,
                    "RATE_LIMITED",
                    "K 線查詢太頻繁，請稍後再試",
                    {"Retry-After": str(math.ceil(wait))},
                )
        wait = self.bucket.try_take(len(requests))
        if wait:
            raise ApiError(
                429, "RATE_LIMITED", "K 線查詢次數已達上限，請稍後再試", {"Retry-After": str(math.ceil(wait))}
            )

        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self._inflight[key] = future
        try:
            rows: list[dict[str, Any]] = []
            for kind, params in requests:
                body = await self._fetch(kind, symbol, params)
                rows.extend(body.get("data") or [])
            # 只留區間內的資料（休市日查 intraday 可能拿到前一個交易日）
            lo, hi = start.isoformat(), end.isoformat()
            rows = [r for r in rows if lo <= str(r.get("date", ""))[:10] <= hi]
            result = normalize(rows, tf)
            if tf in DAILY_TF:
                ttl = DAILY_CACHE_LIVE_SECONDS if end >= today else DAILY_CACHE_PAST_SECONDS
            else:
                ttl = MINUTE_CACHE_OPEN_SECONDS if market_open else MINUTE_CACHE_CLOSED_SECONDS
            self._cache_put(key, result, ttl)
            future.set_result(result)
            return result
        except Exception as exc:
            future.set_exception(exc)
            future.exception()  # 已經取用，避免 "never retrieved" 警告
            raise
        finally:
            self._inflight.pop(key, None)
            future.cancel()  # 還沒完成就是被取消：通知等待者重試；已完成時沒有作用
