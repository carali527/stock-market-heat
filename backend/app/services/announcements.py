"""公告詳細內容：從 raw 重大訊息找出單一公告（SPEC §8.0、§8.1）。

公告 id 是「公司代號-發言日期-發言時間」。raw 檔是以抓取時的資料日期存放，
發言日期（例如週日晚上的公告）可能比資料日期早幾天，所以往後找 10 天。
"""

import math
import re
import threading
import time
from collections import OrderedDict
from datetime import date, timedelta
from typing import Any

from app.market import normalize as nz
from app.market.snapshots import raw_path
from app.market.store import Store, read_json

_ID = re.compile(r"^(?P<symbol>[0-9A-Z]{4,6})-(?P<date>\d{8})-(?P<time>\d{6})$")
SEARCH_DAYS = 10
SOURCES = {"twse_ann": nz.parse_twse_announcements, "tpex_ann": nz.parse_tpex_announcements}

_cache: OrderedDict[tuple[int, str], tuple[float, dict[str, Any] | None]] = OrderedDict()
CACHE_SIZE = 200
MISS_TTL_SECONDS = 60  # 查無的結果只留 60 秒，之後 raw 檔寫入就能找到
_clock = time.monotonic
_lock = threading.Lock()  # 路由是同步的，會在多條執行緒裡同時進來


def find_announcement(store: Store, symbol: str, ann_id: str) -> dict[str, Any] | None:
    m = _ID.match(ann_id)
    if not m or m["symbol"] != symbol:
        return None
    key = (id(store), ann_id)
    now = _clock()
    with _lock:
        hit = _cache.get(key)
        if hit is not None and now < hit[0]:
            _cache.move_to_end(key)
            return hit[1]

    found = None
    start = date(int(m["date"][:4]), int(m["date"][4:6]), int(m["date"][6:]))
    for offset in range(SEARCH_DAYS + 1):
        day = (start + timedelta(days=offset)).isoformat()
        for source, parse in SOURCES.items():
            raw = read_json(store, raw_path(source, day))
            if not raw:
                continue
            found = next((a for a in parse(raw) if a["id"] == ann_id), None)
            if found:
                break
        if found:
            break

    with _lock:
        _cache[key] = (now + (math.inf if found else MISS_TTL_SECONDS), found)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return found
