import pytest

from app.market import indicators as ind


def test_sma_needs_enough_data():
    assert ind.sma([1, 2, 3, 4, 5], 5) == 3
    assert ind.sma([1, 2, 3, 4, 5, 6], 5) == 4
    assert ind.sma([1, 2], 5) is None


def test_volume_ratio_excludes_today():
    assert ind.volume_ratio_5d([10, 10, 10, 10, 10, 30]) == 3
    assert ind.volume_ratio_5d([10, 10, 10, 10, 30]) is None
    assert ind.volume_ratio_5d([0, 0, 0, 0, 0, 30]) is None


def test_rsi_extremes_and_known_value():
    assert ind.rsi(list(range(1, 20))) == 100.0
    assert ind.rsi(list(range(20, 1, -1))) == 0.0
    assert ind.rsi([1.0] * 15) == 50.0
    assert ind.rsi(list(range(10))) is None
    # 漲跌交錯、漲幅是跌幅的 2 倍：avg_gain/avg_loss 收斂到 2，RSI ≈ 66.7
    closes = [100.0]
    for i in range(40):
        closes.append(closes[-1] + (2 if i % 2 == 0 else -1))
    assert ind.rsi(closes) == pytest.approx(66.7, abs=1.5)


def test_high_low_window():
    highs = list(range(300))
    lows = list(range(300))
    assert ind.high_low(highs, lows) == (299, 50)


def test_cross_above():
    closes = [10.0] * 20 + [9.0, 12.0]
    assert ind.cross_above(closes, 20) is True
    assert ind.cross_above([10.0] * 20 + [11.0, 12.0], 20) is False  # 昨天就在均線之上
    assert ind.cross_above([10.0] * 5, 20) is False


def test_gap_pct():
    assert ind.gap_pct(110, 100) == pytest.approx(10)
    assert ind.gap_pct(110, None) is None


def test_zscore_floor_and_clamp():
    assert ind.zscore(5, [1] * 20, 1.0) == 3.0  # std = 0 → 用 floor，結果再 clamp
    assert ind.zscore(2, [1] * 20, 1.0) == 1.0
    assert ind.zscore(-100, [0, 1] * 10, 0.1) == -3.0


def _series(today, base, n=20):
    return [base] * n + [today]


def test_attention_parts_sum_and_weights():
    parts = ind.attention_parts(_series(3, 1), _series(200, 100), _series(1.5, 0.5), (0.4, 0.4, 0.2))
    assert parts["z_news"] == 2.0  # (3-1)/max(0,1)
    assert parts["z_volume"] == 3.0  # (200-100)/10 = 10 → clamp
    assert parts["z_move"] == 2.0  # (1.5-0.5)/0.5
    assert parts["news"] == 0.8 and parts["volume"] == 1.2 and parts["move"] == 0.4
    assert parts["attention"] == pytest.approx(parts["news"] + parts["volume"] + parts["move"])


def test_attention_degraded_rescales_weights():
    parts = ind.attention_parts(_series(9, 1), _series(200, 100), _series(1.5, 0.5), (0.4, 0.4, 0.2), news_ok=False)
    assert parts["news"] == 0
    assert parts["volume"] == pytest.approx(3.0 * 0.4 / 0.6, abs=1e-3)
    assert parts["move"] == pytest.approx(2.0 * 0.2 / 0.6, abs=1e-3)


def test_attention_requires_20_days_history():
    assert ind.attention_parts([1] * 20, [1] * 20, [1] * 20, (0.4, 0.4, 0.2)) is None


@pytest.mark.parametrize(
    ("score", "text"),
    [(2.0, "顯著高於近 20 日"), (1.99, "高於近 20 日"), (1.0, "高於近 20 日"), (0.0, "和近 20 日相近"), (-1.0, "和近 20 日相近"), (-1.01, "低於近 20 日"), (None, "資料不足")],
)
def test_attention_level(score, text):
    assert ind.attention_level(score) == text
