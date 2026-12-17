from app.market.builder import _industries


def _stock(symbol, industry, value):
    return {"symbol": symbol, "industry": industry, "value": value, "is_etf": False, "change_pct": 1.0}


def test_five_day_average_counts_days_without_the_industry_as_zero():
    # 前 5 日：X 只在第一天有 100，第二天沒有 → 平均 50（SPEC：成交值 ÷ 前 5 日的平均成交值）
    history = [[_stock("1", "X", 100)], [_stock("2", "Y", 5)], [_stock("3", "X", 999)]]  # 最後一天是今天，不計入
    out = _industries([_stock("1", "X", 300)], history, total_value=300)
    x = next(i for i in out if i["code"] == "X")
    assert x["valueVs5d"] == 6.0
