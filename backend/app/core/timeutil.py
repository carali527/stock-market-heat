"""時間工具：一律以 Asia/Taipei 計算（SPEC §7.6）。"""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")

MARKET_OPEN = time(9, 0)
MARKET_CLOSE = time(13, 30)


def now_taipei() -> datetime:
    return datetime.now(TAIPEI)


def roc_to_date(value: str) -> date:
    """民國年 `1151125` → 2026-11-25。"""
    value = value.strip()
    if len(value) < 6 or not value.isdigit():
        raise ValueError(f"不是民國年日期：{value!r}")
    return date(int(value[:-4]) + 1911, int(value[-4:-2]), int(value[-2:]))


def roc_month(value: str) -> str:
    """民國年月 `11510` → `2026-10`。"""
    value = value.strip()
    return f"{int(value[:-2]) + 1911:04d}-{int(value[-2:]):02d}"


def compact_to_date(value: str) -> date:
    """西元 `20261130` → 2026-11-30。"""
    value = value.strip()
    return date(int(value[:4]), int(value[4:6]), int(value[6:8]))


def is_trading_day(day: date, holidays: set[str]) -> bool:
    return day.weekday() < 5 and day.isoformat() not in holidays


def market_status(now: datetime, holidays: set[str]) -> str:
    """closed_holiday / pre_open / open / after_close。"""
    local = now.astimezone(TAIPEI)
    if not is_trading_day(local.date(), holidays):
        return "closed_holiday"
    t = local.time()
    if t < MARKET_OPEN:
        return "pre_open"
    if t < MARKET_CLOSE:
        return "open"
    return "after_close"
