"""技術指標與關注度（SPEC §7.4）。全部是純函式，輸入是由舊到新的序列。"""

from statistics import fmean, pstdev

Z_CLAMP = 3.0
ATTENTION_HISTORY = 20
HIGH_LOW_WINDOW = 250
RSI_PERIOD = 14


def sma(values: list[float], n: int) -> float | None:
    if len(values) < n:
        return None
    return fmean(values[-n:])


def volume_ratio_5d(volumes: list[float]) -> float | None:
    """今日成交量 ÷ 前 5 日平均成交量（不含今日）。"""
    if len(volumes) < 6:
        return None
    base = fmean(volumes[-6:-1])
    if base <= 0:
        return None
    return volumes[-1] / base


def rsi(closes: list[float], period: int = RSI_PERIOD) -> float | None:
    """Wilder RSI：先用前 period 個變動的簡單平均起算，之後以 Wilder 平滑。"""
    if len(closes) < period + 1:
        return None
    deltas = [b - a for a, b in zip(closes, closes[1:])]
    gains = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]
    avg_gain = fmean(gains[:period])
    avg_loss = fmean(losses[:period])
    for g, l in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + g) / period
        avg_loss = (avg_loss * (period - 1) + l) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100 - 100 / (1 + rs)


def high_low(highs: list[float], lows: list[float], window: int = HIGH_LOW_WINDOW) -> tuple[float | None, float | None]:
    """近 window 個交易日（含今日）的最高價、最低價。"""
    if not highs or not lows:
        return None, None
    return max(highs[-window:]), min(lows[-window:])


def cross_above(closes: list[float], n: int) -> bool:
    """昨日收盤 ≤ 昨日 MA，而且今日收盤 > 今日 MA。"""
    if len(closes) < n + 1:
        return False
    ma_today = fmean(closes[-n:])
    ma_yesterday = fmean(closes[-n - 1 : -1])
    return closes[-2] <= ma_yesterday and closes[-1] > ma_today


def gap_pct(close: float | None, ma: float | None) -> float | None:
    if close is None or ma is None or ma == 0:
        return None
    return (close - ma) / ma * 100


# ---------- 關注度 ----------


def zscore(today: float, history: list[float], floor: float) -> float:
    """和前 N 日比較；標準差至少為 floor，結果限制在 [−3, 3]。"""
    mean = fmean(history)
    std = max(pstdev(history), floor)
    z = (today - mean) / std
    return max(-Z_CLAMP, min(Z_CLAMP, z))


def attention_parts(
    news: list[float],
    volume: list[float],
    move: list[float],
    weights: tuple[float, float, float],
    *,
    news_ok: bool = True,
) -> dict[str, float] | None:
    """三個序列都是「前 20 日 + 今日」（最後一個是今日）。歷史不足 20 日時回傳 None。

    回傳每一項的 z、貢獻（w × z）與總分。新聞來源失效時 w_news = 0，其餘權重依比例放大。
    """
    n = ATTENTION_HISTORY
    if min(len(news), len(volume), len(move)) < n + 1:
        return None

    w_news, w_vol, w_move = weights
    if not news_ok:
        total = w_vol + w_move
        w_news, w_vol, w_move = 0.0, w_vol / total, w_move / total

    vol_hist = volume[-n - 1 : -1]
    z_news = zscore(news[-1], news[-n - 1 : -1], 1.0) if news_ok else 0.0
    z_vol = zscore(volume[-1], vol_hist, max(fmean(vol_hist) * 0.1, 1.0))
    z_move = zscore(move[-1], move[-n - 1 : -1], 0.5)

    c_news = round(w_news * z_news, 4)
    c_vol = round(w_vol * z_vol, 4)
    c_move = round(w_move * z_move, 4)
    return {
        "z_news": round(z_news, 4),
        "z_volume": round(z_vol, 4),
        "z_move": round(z_move, 4),
        "news": c_news,
        "volume": c_vol,
        "move": c_move,
        "attention": round(c_news + c_vol + c_move, 4),
    }


ATTENTION_LEVELS = (
    (2.0, "顯著高於近 20 日"),
    (1.0, "高於近 20 日"),
    (-1.0, "和近 20 日相近"),
)


def attention_level(score: float | None) -> str:
    if score is None:
        return "資料不足"
    for threshold, text in ATTENTION_LEVELS:
        if score >= threshold:
            return text
    return "低於近 20 日"
