"""API 端的快照載入（SPEC §7.1「API 服務」、§15.6）。

- 啟動時載入最新快照。
- 收到請求時，若距上次檢查超過 10 分鐘，才讀一次 `snapshot/latest.json`，發現新版本就重新載入。不用背景計時器。
- 歷史日期在被請求時才載入，記憶體中最多保留 5 個（LRU）。
"""

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from app.core.errors import ApiError
from app.market.snapshots import HOLIDAYS, INDEX, LATEST, ai_daily_path, snapshot_path
from app.market.store import Store, read_json

CHECK_INTERVAL_SECONDS = 600
EMPTY_RETRY_SECONDS = 30
HISTORY_CACHE_SIZE = 5
MAX_DATES = 60


class Snapshot:
    def __init__(self, data: dict[str, Any], ai: dict[str, Any] | None) -> None:
        self.data = data
        self.date: str = data["date"]
        self.ai = ai
        self.rows: dict[str, dict[str, Any]] = {r["symbol"]: r for r in data["rows"]}
        # 新到舊，市場新聞（不分個股）。部署前產生的舊快照是鉅亨格式（沒有 url），略過（ADR 0016）
        self.news: list[dict[str, Any]] = [n for n in data.get("news", []) if "url" in n]
        self.announcements_by_symbol: dict[str, list[dict[str, Any]]] = {}
        for a in data.get("recentAnnouncements", []):
            self.announcements_by_symbol.setdefault(a["symbol"], []).append(a)


class SnapshotService:
    def __init__(self, store: Store, clock: Callable[[], float] = time.monotonic) -> None:
        self.store = store
        self._clock = clock
        self._lock = threading.Lock()
        self._latest: Snapshot | None = None
        self._latest_meta: dict[str, Any] | None = None
        self._dates: list[str] = []
        self._holidays: set[str] = set()
        self._history: OrderedDict[str, Snapshot] = OrderedDict()
        self._checked_at: float | None = None

    # ---------- 載入 ----------

    def _load(self, day: str) -> Snapshot | None:
        data = read_json(self.store, snapshot_path(day))
        if data is None:
            return None
        return Snapshot(data, read_json(self.store, ai_daily_path(day)))

    def refresh(self) -> None:
        """讀 latest.json、index.json、holidays.json；有新版本就重新載入。"""
        meta = read_json(self.store, LATEST)
        index = read_json(self.store, INDEX) or {"dates": []}
        holidays = read_json(self.store, HOLIDAYS) or []
        # 讀檔都在鎖外做，避免大檔下載時其他請求全部等在鎖上
        loaded = None
        if meta is not None and (self._latest is None or meta != self._latest_meta):
            loaded = self._load(meta["date"])
        ai = None
        if (
            meta is not None
            and self._latest is not None
            and meta == self._latest_meta
            and (self._latest.ai is None or self._latest.ai.get("status") != "ready")
        ):
            ai = read_json(self.store, ai_daily_path(self._latest.date))
        with self._lock:
            self._checked_at = self._clock()
            self._dates = index["dates"][:MAX_DATES]
            self._holidays = set(holidays)
            if meta is None:
                return
            if loaded is not None:
                self._latest, self._latest_meta = loaded, meta
                self._history.pop(loaded.date, None)
            elif ai is not None and self._latest is not None:
                self._latest.ai = ai

    def _maybe_refresh(self) -> None:
        with self._lock:
            interval = CHECK_INTERVAL_SECONDS if self._latest else EMPTY_RETRY_SECONDS
            if self._checked_at is not None and self._clock() - self._checked_at < interval:
                return
            self._checked_at = self._clock()  # 先佔住：重載期間同時到達的請求不再重複讀檔
        self.refresh()

    # ---------- 查詢 ----------

    @property
    def holidays(self) -> set[str]:
        self._maybe_refresh()
        return self._holidays

    def latest_date(self) -> str | None:
        self._maybe_refresh()
        return self._latest.date if self._latest else None

    def peek_latest(self) -> Snapshot | None:
        """只回傳記憶體中目前的最新快照，不讀檔。給 event loop 上的呼叫端用（例如 WebSocket 的代碼檢查）。"""
        return self._latest

    def latest(self) -> Snapshot:
        self._maybe_refresh()
        if self._latest is None:
            raise ApiError(503, "DATA_NOT_READY", "資料尚未準備好，請稍後再試")
        return self._latest

    def dates(self) -> list[str]:
        self._maybe_refresh()
        return list(self._dates)

    def get(self, day: str | None) -> Snapshot:
        latest = self.latest()
        if day is None or day == latest.date:
            return latest
        if day not in self._dates:
            raise ApiError(404, "NOT_FOUND", "查無該日資料")
        with self._lock:
            if day in self._history:
                self._history.move_to_end(day)
                return self._history[day]
        loaded = self._load(day)
        if loaded is None:
            raise ApiError(404, "NOT_FOUND", "查無該日資料")
        with self._lock:
            self._history[day] = loaded
            while len(self._history) > HISTORY_CACHE_SIZE:
                self._history.popitem(last=False)
        return loaded
