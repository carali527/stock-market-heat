"""富果 WebSocket 與訂閱預算（SPEC §8.3、§11.1）。

全站只維持一條富果連線，訂閱數不超過 FUGLE_MAX_SUBSCRIPTIONS（免費方案 5）：
- 參考計數：記錄每檔目前有哪些 client 在看。
- 延遲取消：計數歸零後等 60 秒才 unsubscribe，使用者快速切換時不反覆訂閱。
- LRU 淘汰：額度用完時，先淘汰沒人看、而且最久沒被使用的代碼。
- 額滿通知：所有訂閱都有人在看時，回傳 subscription_full。
- 預先訂閱的代碼（FUGLE_STREAM_SYMBOLS）計入上限，不會被淘汰。
- 不存在的代碼直接擋掉：富果會接受任何字串並佔用名額（實測）。
- 伺服器端的連線上限（ADR 0020）：前端的「每個瀏覽器最多 2 檔」只是約定，伺服器也檢查每條連線、每個 IP 的檔數與連線數。

連線失敗時指數退避重連（2–60 秒，加最多 1 秒隨機），連線維持超過 120 秒後重設；
認證或方案錯誤則停止重試，狀態顯示在 /health。
"""

import asyncio
import contextlib
import json
import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

URL = "wss://api.fugle.tw/marketdata/v1.0/stock/streaming"
UNSUBSCRIBE_DELAY_SECONDS = 60
SWEEP_INTERVAL_SECONDS = 5
CLIENT_HEARTBEAT_SECONDS = 15
UPSTREAM_IDLE_TIMEOUT_SECONDS = 75  # 富果每 30 秒送一次心跳
STABLE_CONNECTION_SECONDS = 120
CLIENT_QUEUE_SIZE = 512
FULL_MESSAGE = "即時訂閱已滿，已改用非即時資料"
# 連線上限（ADR 0020）。正常的前端不會超過：leader 只有一條連線、最多訂閱 2 檔（ADR 0003）。
MAX_SYMBOLS_PER_CONNECTION = 2
MAX_SYMBOLS_PER_IP = 2  # 同一個 IP 的所有連線合計；同一檔只算一次
MAX_CONNECTIONS_PER_IP = 20  # 同一個 IP 同時開著的連線數，防止大量閒置連線
CONNECTION_FULL_MESSAGE = "同一條連線的即時訂閱已滿，已改用非即時資料"
IP_FULL_MESSAGE = "同一個網路的即時訂閱已滿，已改用非即時資料"
PERMANENT_ERRORS = (
    "Invalid authentication credentials",
    "Cannot switch user on an authenticated connection",
    "Your plan does not support this product type",
)


def retry_delay(attempt: int) -> float:
    return min(60.0, 2.0 * 2**attempt) + random.random()


def normalize_candle(row: dict[str, Any]) -> dict[str, Any]:
    """富果分 K 成交量是張，換算成股數（和 candles API 一致）。"""
    volume = row.get("volume")
    return {
        "time": row.get("date"),
        "open": row.get("open"),
        "high": row.get("high"),
        "low": row.get("low"),
        "close": row.get("close"),
        "volume": None if volume is None else int(volume * 1000),
    }


@dataclass
class Subscription:
    upstream_id: str | None = None
    last_used: float = 0.0
    idle_since: float | None = None


@dataclass
class Client:
    queue: asyncio.Queue
    symbols: set[str] = field(default_factory=set)
    ip: str | None = None  # None：沒有 IP 的連線（測試用），不套用每 IP 的上限


class RealtimeHub:
    def __init__(
        self,
        api_key: str,
        *,
        max_subscriptions: int = 5,
        preset: tuple[str, ...] = (),
        is_valid_symbol: Callable[[str], bool] = lambda _s: True,
        clock: Callable[[], float] = time.monotonic,
        connect: Callable[..., Any] | None = None,
    ) -> None:
        self.api_key = api_key
        self.max_subscriptions = max_subscriptions
        self.preset = tuple(dict.fromkeys(s for s in preset if s))[:max_subscriptions]
        self.is_valid_symbol = is_valid_symbol
        self._clock = clock
        self._connect = connect
        self.state = "disabled" if not api_key else "idle"
        self.error: str | None = None
        self.clients: dict[int, Client] = {}
        self.ip_clients: dict[str, set[int]] = {}  # IP → 這個 IP 的連線 cid
        self.refs: dict[str, set[int]] = {}
        self.subs: dict[str, Subscription] = {}
        self.candles: dict[str, dict[str, dict[str, Any]]] = {}
        self._next_client = 0
        self._upstream: Any = None
        self._tasks: list[asyncio.Task] = []
        for symbol in self.preset:
            self.subs[symbol] = Subscription(last_used=clock())

    # ---------- client ----------

    def register(self, ip: str | None = None) -> tuple[int, asyncio.Queue]:
        self._next_client += 1
        queue: asyncio.Queue = asyncio.Queue(maxsize=CLIENT_QUEUE_SIZE)
        self.clients[self._next_client] = Client(queue, ip=ip)
        if ip is not None:
            self.ip_clients.setdefault(ip, set()).add(self._next_client)
        return self._next_client, queue

    async def unregister(self, cid: int) -> None:
        self._detach(cid)

    def connections_from(self, ip: str) -> int:
        return len(self.ip_clients.get(ip, ()))

    def _symbols_from_ip(self, ip: str) -> set[str]:
        """同一個 IP 的所有連線，目前合計訂閱的代碼。"""
        held: set[str] = set()
        for cid in self.ip_clients.get(ip, ()):
            client = self.clients.get(cid)
            if client is not None:
                held |= client.symbols
        return held

    def _detach(self, cid: int) -> None:
        """移除一條連線：釋放它的參考計數，並更新同一 IP 的連線索引。"""
        client = self.clients.pop(cid, None)
        if client is None:
            return
        if client.ip is not None:
            cids = self.ip_clients.get(client.ip, set())
            cids.discard(cid)
            if not cids:
                self.ip_clients.pop(client.ip, None)
        for symbol in list(client.symbols):
            self._drop_ref(cid, symbol)

    def status_message(self) -> dict[str, Any]:
        state = {"authenticated": "authenticated", "error": "error"}.get(self.state, "reconnecting")
        msg: dict[str, Any] = {"type": "status", "state": state}
        if state == "error":
            msg["message"] = "即時行情暫時無法使用，已改用非即時資料"
        return msg

    def _send(self, cid: int, message: dict[str, Any]) -> None:
        client = self.clients.get(cid)
        if client is None:
            return
        try:
            client.queue.put_nowait(message)
        except asyncio.QueueFull:
            # 太慢的 client 直接斷開，不能拖住上游
            self._detach(cid)
            with contextlib.suppress(asyncio.QueueFull):
                client.queue.get_nowait()
                client.queue.put_nowait(None)

    def _publish(self, symbol: str | None, message: dict[str, Any]) -> None:
        targets = self.clients.keys() if symbol is None else self.refs.get(symbol, set())
        for cid in list(targets):
            self._send(cid, message)

    def _snapshot(self, symbol: str) -> dict[str, Any] | None:
        rows = self.candles.get(symbol)
        if rows is None:
            return None
        return {"type": "snapshot", "symbol": symbol, "candles": [rows[k] for k in sorted(rows)]}

    async def subscribe(self, cid: int, symbol: str) -> None:
        client = self.clients.get(cid)
        if client is None:
            return
        if not self.is_valid_symbol(symbol):
            self._send(cid, {"type": "status", "state": "error", "symbol": symbol, "message": "查無此股票"})
            return
        if self.state in ("disabled", "error"):
            self._send(cid, self.status_message())
            return

        if symbol not in client.symbols:  # 已經在這條連線上的代碼，不佔額外名額
            if len(client.symbols) >= MAX_SYMBOLS_PER_CONNECTION:
                self._send(cid, {"type": "subscription_full", "symbol": symbol, "message": CONNECTION_FULL_MESSAGE})
                return
            if client.ip is not None:
                held = self._symbols_from_ip(client.ip)
                if symbol not in held and len(held) >= MAX_SYMBOLS_PER_IP:
                    self._send(cid, {"type": "subscription_full", "symbol": symbol, "message": IP_FULL_MESSAGE})
                    return

        now = self._clock()
        if symbol in self.subs:
            sub = self.subs[symbol]
        else:
            if len(self.subs) >= self.max_subscriptions and not await self._evict_one():
                self._send(cid, {"type": "subscription_full", "symbol": symbol, "message": FULL_MESSAGE})
                return
            if symbol in self.subs:  # 淘汰時的 await 期間，另一個請求可能已經訂閱同一檔；沿用它，不重複訂閱
                sub = self.subs[symbol]
            else:
                # idle_since 先設好：如果下面的 await 期間請求被取消，這筆沒人用的訂閱仍會被延遲取消清掉
                sub = self.subs[symbol] = Subscription(idle_since=now)
                await self._upstream_subscribe(symbol)

        sub.last_used, sub.idle_since = now, None
        self.refs.setdefault(symbol, set()).add(cid)
        client.symbols.add(symbol)
        snapshot = self._snapshot(symbol)
        if snapshot:
            self._send(cid, snapshot)
        self._ensure_running()

    async def unsubscribe(self, cid: int, symbol: str) -> None:
        client = self.clients.get(cid)
        if client is not None:
            client.symbols.discard(symbol)
        self._drop_ref(cid, symbol)

    def _drop_ref(self, cid: int, symbol: str) -> None:
        refs = self.refs.get(symbol)
        if refs is None:
            return
        refs.discard(cid)
        if not refs:
            self.refs.pop(symbol, None)
            sub = self.subs.get(symbol)
            if sub is not None:
                sub.idle_since = self._clock()

    # ---------- 訂閱預算 ----------

    def _evictable(self) -> list[str]:
        return [s for s, sub in self.subs.items() if s not in self.preset and not self.refs.get(s)]

    async def _evict_one(self) -> bool:
        candidates = self._evictable()
        if not candidates:
            return False
        victim = min(candidates, key=lambda s: self.subs[s].last_used)
        await self._remove(victim)
        return True

    async def _remove(self, symbol: str) -> None:
        sub = self.subs.pop(symbol, None)
        self.candles.pop(symbol, None)
        if sub and sub.upstream_id:
            await self._upstream_send({"event": "unsubscribe", "data": {"id": sub.upstream_id}})

    async def sweep(self) -> None:
        """延遲取消：沒人看超過 60 秒的代碼才 unsubscribe。"""
        now = self._clock()
        for symbol in list(self.subs):
            sub = self.subs.get(symbol)  # 等待上游送出期間，這檔可能已被淘汰
            if sub is None or symbol in self.preset or self.refs.get(symbol) or sub.idle_since is None:
                continue
            if now - sub.idle_since >= UNSUBSCRIBE_DELAY_SECONDS:
                await self._remove(symbol)

    # ---------- 上游 ----------

    async def _upstream_send(self, message: dict[str, Any]) -> None:
        if self._upstream is None or self.state != "authenticated":
            return
        try:
            await self._upstream.send(json.dumps(message))
        except Exception as exc:  # 斷線由 run() 處理
            log.warning("fugle send failed: %s", type(exc).__name__)

    async def _upstream_subscribe(self, symbol: str) -> None:
        await self._upstream_send({"event": "subscribe", "data": {"channel": "candles", "symbol": symbol}})

    async def handle_upstream(self, message: dict[str, Any]) -> None:
        event = message.get("event")
        data = message.get("data") or {}
        if event == "authenticated":
            self.state, self.error = "authenticated", None
            self.candles.clear()
            for symbol, sub in list(self.subs.items()):  # 送出期間可能有新訂閱加入，不能直接迭代 dict
                if self.subs.get(symbol) is not sub:  # 送出期間已被移除
                    continue
                sub.upstream_id = None
                await self._upstream_subscribe(symbol)
            self._publish(None, self.status_message())
        elif event == "subscribed":
            sub = self.subs.get(data.get("symbol"))
            if sub is not None:
                sub.upstream_id = data.get("id")
            else:  # 訂閱途中已經被移除
                await self._upstream_send({"event": "unsubscribe", "data": {"id": data.get("id")}})
        elif event in ("snapshot", "data") and message.get("channel") == "candles":
            symbol = data.get("symbol")
            if symbol not in self.subs:
                return
            if event == "snapshot":
                rows = [normalize_candle(r) for r in data.get("data") or []]
                self.candles[symbol] = {r["time"]: r for r in rows}
                self._publish(symbol, self._snapshot(symbol) or {})
            else:
                candle = normalize_candle(data)
                cache = self.candles.setdefault(symbol, {})
                if cache and str(next(iter(cache)))[:10] != str(candle["time"])[:10]:
                    cache.clear()  # 換日
                cache[candle["time"]] = candle
                self.subs[symbol].last_used = self._clock()
                self._publish(symbol, {"type": "candle", "symbol": symbol, "candle": candle})
        elif event == "error":
            text = str(data.get("message") or "")
            if "Subscription limit exceeded" in text:
                await self._handle_limit_exceeded()
            elif any(e in text for e in PERMANENT_ERRORS):
                self.state, self.error = "error", text
                self._publish(None, self.status_message())
            else:
                log.warning("fugle error: %s", text)

    async def _handle_limit_exceeded(self) -> None:
        """上游額度比我們以為的少（例如別處也在用同一把金鑰）：撤掉還沒拿到 id 的訂閱。"""
        pending = [s for s, sub in self.subs.items() if sub.upstream_id is None and s not in self.preset]
        if not pending:
            return
        symbol = max(pending, key=lambda s: self.subs[s].last_used)
        self.subs.pop(symbol, None)
        self._publish(symbol, {"type": "subscription_full", "symbol": symbol, "message": FULL_MESSAGE})
        for cid in self.refs.pop(symbol, set()):
            client = self.clients.get(cid)
            if client:
                client.symbols.discard(symbol)

    # ---------- 背景工作 ----------

    def _ensure_running(self) -> None:
        if self._tasks or self.state in ("disabled", "error"):
            return
        with contextlib.suppress(RuntimeError):  # 沒有 event loop（純單元測試）
            loop = asyncio.get_running_loop()
            self._tasks = [loop.create_task(self._run()), loop.create_task(self._housekeeping())]

    def start(self) -> None:
        """啟動時呼叫：有預先訂閱的代碼才立即連線，否則等第一個 client。"""
        if self.preset:
            self._ensure_running()

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks = []

    async def _housekeeping(self) -> None:
        last_ping = self._clock()
        while True:
            await asyncio.sleep(SWEEP_INTERVAL_SECONDS)
            await self.sweep()
            if self._clock() - last_ping >= CLIENT_HEARTBEAT_SECONDS:
                last_ping = self._clock()
                self._publish(None, {"type": "heartbeat"})

    async def _run(self) -> None:
        import websockets

        connect = self._connect or websockets.connect
        attempt = 0
        while self.state != "error":
            connected_at = self._clock()
            self.state = "connecting"
            try:
                async with connect(URL, open_timeout=30, ping_interval=20, ping_timeout=30) as upstream:
                    self._upstream = upstream
                    await upstream.send(json.dumps({"event": "auth", "data": {"apikey": self.api_key}}))
                    while self.state != "error":
                        raw = await asyncio.wait_for(upstream.recv(), timeout=UPSTREAM_IDLE_TIMEOUT_SECONDS)
                        await self.handle_upstream(json.loads(raw))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("fugle streaming disconnected: %s", type(exc).__name__)
            finally:
                self._upstream = None
                for sub in self.subs.values():
                    sub.upstream_id = None
            if self.state == "error":
                return
            self.state = "reconnecting"
            self._publish(None, self.status_message())
            if self._clock() - connected_at >= STABLE_CONNECTION_SECONDS:
                attempt = 0
            await asyncio.sleep(retry_delay(attempt))
            attempt += 1
