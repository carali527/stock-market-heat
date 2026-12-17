"""AI 端點的成本保護（SPEC §10.4、§15.7）。目的是保護成本，不是身分驗證。

- Origin 檢查：只接受本站網域，擋掉其他網站在瀏覽器中呼叫。
- 每個 IP：每天 10 次（Asia/Taipei 日期）、每分鐘 5 次。
- 全站每天 200 次，作為費用的最後一道保險。
- 同題快取：key 是 (symbol, template, asOf[, 篩選條件])，當天結束後失效；命中不扣次數；追問不快取。
- 全部放在記憶體：服務最多 1 個 instance，冷啟動時計數歸零（§15.6）。
"""

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import datetime, timedelta

from fastapi import Request, WebSocket

from app.core.errors import ApiError
from app.core.timeutil import TAIPEI


# Cloud Run 網域對應時，Google 前端會把真實 IP 附加在 X-Forwarded-For 的最右邊；只信任這一層（§15.7）
TRUSTED_PROXY_HOPS = 1


def client_ip(request: Request | WebSocket) -> str:
    """限流用的 IP（§15.7）。

    X-Forwarded-For 左邊的位址是客戶端自己帶的，可以任意偽造，所以只取信任的代理附加的最後一個位址。
    沒有這個 header（直接連線）時，用連線的位址。
    """
    values = request.headers.getlist("x-forwarded-for")
    hops = [h.strip() for v in values for h in v.split(",") if h.strip()]
    if len(hops) >= TRUSTED_PROXY_HOPS:
        return hops[-TRUSTED_PROXY_HOPS]
    return request.client.host if request.client else "unknown"


def check_origin(request: Request, allowed: tuple[str, ...]) -> None:
    origin = (request.headers.get("origin") or "").rstrip("/")
    if origin not in allowed:
        raise ApiError(403, "FORBIDDEN_ORIGIN", "不允許從這個網站呼叫 AI 解讀")


class AiGuard:
    def __init__(
        self,
        daily_ip_limit: int,
        per_minute_limit: int,
        global_daily_limit: int,
        now: Callable[[], datetime] = lambda: datetime.now(TAIPEI),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.daily_ip_limit = daily_ip_limit
        self.per_minute_limit = per_minute_limit
        self.global_daily_limit = global_daily_limit
        self._now = now
        self._clock = clock
        self._lock = threading.Lock()
        self._day = ""
        self._daily: dict[str, int] = defaultdict(int)
        self._global = 0
        self._minute: dict[str, deque[float]] = defaultdict(deque)
        self._last_sweep = float("-inf")
        self._cache: dict[tuple, str] = {}

    # ---------- 日期切換 ----------

    def _roll(self) -> str:
        day = self._now().astimezone(TAIPEI).date().isoformat()
        if day != self._day:
            self._day = day
            self._daily.clear()
            self._global = 0
            self._cache.clear()  # 同題快取當天結束後失效
        return day

    def _reset_at(self) -> datetime:
        today = self._now().astimezone(TAIPEI).date()
        return datetime.combine(today + timedelta(days=1), datetime.min.time(), TAIPEI)

    def _seconds_to_reset(self) -> int:
        return max(1, math.ceil((self._reset_at() - self._now()).total_seconds()))

    # ---------- 次數 ----------

    def quota(self, ip: str) -> dict:
        """不扣次數，也不受限流限制（§8.4）。"""
        with self._lock:
            self._roll()
            return {
                "remainingToday": max(0, self.daily_ip_limit - self._daily.get(ip, 0)),  # .get：查詢不建立 key
                "dailyLimit": self.daily_ip_limit,
                "globalRemaining": max(0, self.global_daily_limit - self._global),
                "resetAt": self._reset_at().isoformat(timespec="seconds"),
            }

    def consume(self, ip: str) -> int:
        """檢查並扣 1 次；超過時在開始串流之前就丟出 429。回傳今天剩下的次數。"""
        with self._lock:
            self._roll()
            if self._global >= self.global_daily_limit:
                raise ApiError(
                    429, "RATE_LIMITED", "今日 AI 額度已用完，請明天再試", {"Retry-After": str(self._seconds_to_reset())}
                )
            if self._daily[ip] >= self.daily_ip_limit:
                raise ApiError(
                    429,
                    "RATE_LIMITED",
                    "今日 AI 使用次數已達上限，請明天再試",
                    {"Retry-After": str(self._seconds_to_reset())},
                )
            now = self._clock()
            self._sweep_minute(now)
            window = self._minute[ip]
            while window and now - window[0] >= 60:
                window.popleft()
            if len(window) >= self.per_minute_limit:
                wait = math.ceil(60 - (now - window[0]))
                raise ApiError(429, "RATE_LIMITED", "AI 使用太頻繁，請稍後再試", {"Retry-After": str(max(1, wait))})
            window.append(now)
            self._daily[ip] += 1
            self._global += 1
            return self.daily_ip_limit - self._daily[ip]

    def _sweep_minute(self, now: float) -> None:
        """每分鐘清一次：刪掉最近一分鐘內沒有請求的 IP，避免 IP 數量只增不減。"""
        if now - self._last_sweep < 60:
            return
        self._last_sweep = now
        for ip in list(self._minute):
            window = self._minute[ip]
            while window and now - window[0] >= 60:
                window.popleft()
            if not window:
                del self._minute[ip]

    def refund(self, ip: str) -> None:
        """上游失敗、還沒產生任何內容時退回次數。"""
        with self._lock:
            if self._daily.get(ip, 0) > 0:
                self._daily[ip] -= 1
            if self._global > 0:
                self._global -= 1

    def remaining(self, ip: str) -> int:
        return self.quota(ip)["remainingToday"]

    # ---------- 同題快取 ----------

    def cached(self, key: tuple) -> str | None:
        with self._lock:
            self._roll()
            return self._cache.get(key)

    def store(self, key: tuple, text: str) -> None:
        with self._lock:
            self._roll()
            self._cache[key] = text
