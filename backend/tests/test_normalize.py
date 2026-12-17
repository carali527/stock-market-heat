from datetime import date

import pytest

from app.core.timeutil import market_status, roc_month, roc_to_date
from app.market import normalize as nz
from tests.conftest import load_fixture


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1,234.50", 1234.5), ("+51.00", 51.0), ("-0.5000", -0.5), ("--", None), (" ---", None), ("", None), ("N/A", None), (None, None)],
)
def test_clean_number(raw, expected):
    assert nz.clean_number(raw) == expected


def test_roc_dates():
    assert roc_to_date("1151125") == date(2026, 11, 25)
    assert roc_to_date("991231") == date(2010, 12, 31)
    assert roc_month("11510") == "2026-10"


@pytest.mark.parametrize(
    ("code", "kind"),
    [
        ("2330", "common"),
        ("9103", "common"),  # TDR 當普通股
        ("0050", "etf"),
        ("00631L", "etf"),
        ("00679B", "etf"),
        ("006201", "etf"),
        ("2881A", None),  # 特別股
        ("01001T", None),
        ("020000", None),
        ("700019", None),  # 權證
    ],
)
def test_classify(code, kind):
    assert nz.classify(code) == kind


def test_change_pct_uses_previous_close():
    assert nz.change_pct(105.0, 5.0) == 5.0
    assert nz.change_pct(None, 1.0) is None
    assert nz.change_pct(1.0, 1.0) is None


def test_parse_twse_day_filters_and_cleans():
    rows = nz.parse_twse_day(load_fixture("twse_day"))
    assert set(rows) == {"2330", "2317", "2454", "1101", "1423", "9103", "0050", "00400A", "2881", "00631L"}
    tsmc = rows["2330"]
    assert tsmc["market"] == "TSE" and tsmc["is_etf"] is False
    assert tsmc["close"] == 2280.0 and tsmc["change"] == 100.0 and tsmc["volume"] == 67300182
    assert rows["0050"]["is_etf"] is True
    assert rows["1423"]["close"] is None  # 無成交


def test_parse_tpex_day_handles_no_trade():
    rows = nz.parse_tpex_day(load_fixture("tpex_day"))
    assert "700019" not in rows and "020001" not in rows
    assert rows["6488"]["change"] == 51.0 and rows["6488"]["market"] == "OTC"
    assert rows["00679B"]["is_etf"] is True


def test_valuation_nulls():
    twse = nz.parse_twse_valuation([{"Code": "1", "PEratio": "", "DividendYield": "3.1", "PBratio": "0.8"}])
    tpex = nz.parse_tpex_valuation([{"SecuritiesCompanyCode": "2", "PriceEarningRatio": "N/A", "YieldRatio": "1", "PriceBookRatio": "2"}])
    assert twse["1"]["pe"] is None and twse["1"]["dividend_yield"] == 3.1
    assert tpex["2"]["pe"] is None


def test_revenue_takes_latest_month():
    rows = [
        {"公司代號": "1101", "資料年月": "11509", "營業收入-去年同月增減(%)": "1"},
        {"公司代號": "1101", "資料年月": "11510", "營業收入-去年同月增減(%)": "17.828005"},
    ]
    assert nz.parse_revenue(rows)["1101"] == {"revenue_yoy_pct": 17.83, "revenue_month": "2026-10"}


def test_announcements_strip_key_space_and_build_id():
    anns = nz.parse_twse_announcements(load_fixture("twse_ann"))
    first = anns[0]
    assert first["subject"]  # `主旨 ` 的尾端空格已處理
    assert first["id"] == "4977-20261130-091022"
    assert first["time"] == "09:10:22"
    assert first["date"] == "2026-11-30"
    tpex = nz.parse_tpex_announcements(load_fixture("tpex_ann"))
    assert tpex[0]["symbol"] == "3489" and "\r" not in tpex[0]["description"]


def test_holidays_exclude_trading_markers():
    days = nz.parse_holidays(load_fixture("holidays"))
    assert "2027-01-01" in days
    assert "2027-02-02" in days  # 只辦結算交割、無交易
    assert "2027-01-04" not in days  # 開始交易日
    assert "2027-02-01" not in days  # 最後交易日
    assert "2027-02-11" not in days


def test_merge_holidays_keeps_other_years():
    merged = nz.merge_holidays(["2026-12-25", "2027-01-01", "2027-03-01"], ["2027-01-01", "2027-02-02"])
    assert merged == ["2026-12-25", "2027-01-01", "2027-02-02"]


def test_twse_index_exact_name_match():
    idx = nz.parse_twse_index(load_fixture("twse_index"))
    assert idx == {"code": "TAIEX", "name": "加權指數", "date": "2026-11-30", "close": 41119.55, "change": 1811.47, "changePct": 4.61}


def test_twse_index_negative_sign():
    rows = [{"日期": "1151130", "指數": nz.TAIEX_NAME, "收盤指數": "100", "漲跌": "-", "漲跌點數": "2.00", "漲跌百分比": "1.96"}]
    idx = nz.parse_twse_index(rows)
    assert idx["change"] == -2.0 and idx["changePct"] == -1.96


def test_tpex_index_matches_date():
    idx = nz.parse_tpex_index(load_fixture("tpex_index"), date(2026, 11, 30))
    assert idx["close"] == 303.09 and idx["changePct"] == round(17.32 / (303.09 - 17.32) * 100, 2)
    assert nz.parse_tpex_index(load_fixture("tpex_index"), date(2026, 12, 1)) is None


def _day_row(code="2330", is_etf=False):
    return {"symbol": code, "name": "x", "market": "TSE", "is_etf": is_etf, "close": 105.0, "change": 5.0}


def test_build_daily_rows_carries_previous_when_source_failed():
    previous = {"2330": {"industry": "24", "pe": 20.0, "dividend_yield": 2.0, "pb": 5.0, "revenue_yoy_pct": 10.0, "revenue_month": "2026-09"}}
    rows = nz.build_daily_rows(
        {"2330": _day_row()},
        valuation=None,
        industries=None,
        revenue=None,
        announcement_counts={},
        previous=previous,
    )
    row = rows[0]
    assert row["industry"] == "24" and row["pe"] == 20.0 and row["revenue_month"] == "2026-09"
    assert row["change_pct"] == 5.0 and row["announcement_count"] == 0


def test_build_daily_rows_uses_fresh_values_and_etf_industry():
    rows = nz.build_daily_rows(
        {"2330": _day_row(), "2317": _day_row("2317"), "0050": _day_row("0050", is_etf=True)},
        valuation={"2330": {"pe": 25.0, "dividend_yield": 1.0, "pb": 7.0}},
        industries={"2330": "24"},
        revenue={},
        announcement_counts={},
        previous={"2330": {"revenue_yoy_pct": 10.0}, "2317": {"industry": "99"}},
    )
    by = {r["symbol"]: r for r in rows}
    assert by["0050"]["industry"] == "00" and by["0050"]["pe"] is None
    assert by["2330"]["pe"] == 25.0
    assert by["2330"]["revenue_yoy_pct"] is None  # 來源成功但沒有這檔：不沿用
    assert by["2317"]["industry"] is None  # 公司清單成功但沒有這檔：不沿用前一日的產業


@pytest.mark.parametrize(
    ("iso", "expected"),
    [
        ("2026-11-30T08:59:00+08:00", "pre_open"),
        ("2026-11-30T09:00:00+08:00", "open"),
        ("2026-11-30T13:29:59+08:00", "open"),
        ("2026-11-30T13:30:00+08:00", "after_close"),
        ("2026-11-29T10:00:00+08:00", "closed_holiday"),  # 週日
        ("2026-12-25T10:00:00+08:00", "closed_holiday"),  # 休市日清單
        ("2026-11-30T02:00:00+00:00", "open"),  # UTC 轉 Asia/Taipei
    ],
)
def test_market_status(iso, expected):
    from datetime import datetime

    assert market_status(datetime.fromisoformat(iso), {"2026-12-25"}) == expected
