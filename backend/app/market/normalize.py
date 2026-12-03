"""交易所原始回應 → 正規化日資料（SPEC §5.1、§7.3）。全部是純函式。"""

import re
from collections import Counter
from datetime import date
from typing import Any

from app.core.timeutil import compact_to_date, roc_month, roc_to_date

_NULLS = {"", "-", "--", "---", "----", "N/A", "NA", "－", "—"}
_COMMON = re.compile(r"^\d{4}$")  # 00 開頭的先被 _ETF 接走
_ETF = re.compile(r"^00\d{2,4}[A-Z]?$")


# ---------- 清洗 ----------


def clean_number(value: Any) -> float | None:
    """去掉千分位與正號；`--`、空字串、N/A 轉成 None。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace(" ", "")
    if text in _NULLS:
        return None
    if text.startswith("+"):
        text = text[1:]
    try:
        return float(text)
    except ValueError:
        return None


def _int(value: Any) -> int | None:
    number = clean_number(value)
    return None if number is None else int(round(number))


def _strip_keys(row: dict[str, Any]) -> dict[str, Any]:
    """`t187ap04_L` 的 `主旨 ` key 後面多一個空格，統一去掉。"""
    return {str(k).strip(): v for k, v in row.items()}


def classify(code: str) -> str | None:
    """`common`（4 位數字、非 00 開頭，含 TDR 91xx）、`etf`（00 開頭），其餘排除（SPEC §5.1）。"""
    code = code.strip()
    if _ETF.match(code):
        return "etf"
    if _COMMON.match(code):
        return "common"
    return None


def change_pct(close: float | None, change: float | None) -> float | None:
    """以前一日收盤（close − change）計算漲跌幅。"""
    if close is None or change is None:
        return None
    prev = close - change
    if prev <= 0:
        return None
    return round(change / prev * 100, 2)


# ---------- 日成交 ----------


def data_date(rows: list[dict[str, Any]], key: str = "Date") -> date:
    """一份回應中最多列使用的日期（民國年）。"""
    counts = Counter(str(r.get(key, "")).strip() for r in rows if r.get(key))
    if not counts:
        raise ValueError("回應中沒有日期欄位")
    return roc_to_date(counts.most_common(1)[0][0])


def parse_twse_day(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        code = str(r.get("Code", "")).strip()
        kind = classify(code)
        if kind is None:
            continue
        out[code] = {
            "symbol": code,
            "name": str(r.get("Name", "")).strip(),
            "market": "TSE",
            "is_etf": kind == "etf",
            "open": clean_number(r.get("OpeningPrice")),
            "high": clean_number(r.get("HighestPrice")),
            "low": clean_number(r.get("LowestPrice")),
            "close": clean_number(r.get("ClosingPrice")),
            "change": clean_number(r.get("Change")),
            "volume": _int(r.get("TradeVolume")),
            "value": _int(r.get("TradeValue")),
        }
    return out


def parse_tpex_day(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        code = str(r.get("SecuritiesCompanyCode", "")).strip()
        kind = classify(code)
        if kind is None:
            continue
        close = clean_number(r.get("Close"))
        out[code] = {
            "symbol": code,
            "name": str(r.get("CompanyName", "")).strip(),
            "market": "OTC",
            "is_etf": kind == "etf",
            "open": clean_number(r.get("Open")),
            "high": clean_number(r.get("High")),
            "low": clean_number(r.get("Low")),
            "close": close,
            "change": clean_number(r.get("Change")) if close is not None else None,
            "volume": _int(r.get("TradingShares")),
            "value": _int(r.get("TransactionAmount")),
        }
    return out


# ---------- 估值、產業、營收 ----------


def parse_twse_valuation(rows: list[dict[str, Any]]) -> dict[str, dict[str, float | None]]:
    return {
        str(r.get("Code", "")).strip(): {
            "pe": clean_number(r.get("PEratio")),
            "dividend_yield": clean_number(r.get("DividendYield")),
            "pb": clean_number(r.get("PBratio")),
        }
        for r in rows
    }


def parse_tpex_valuation(rows: list[dict[str, Any]]) -> dict[str, dict[str, float | None]]:
    return {
        str(r.get("SecuritiesCompanyCode", "")).strip(): {
            "pe": clean_number(r.get("PriceEarningRatio")),
            "dividend_yield": clean_number(r.get("YieldRatio")),
            "pb": clean_number(r.get("PriceBookRatio")),
        }
        for r in rows
    }


def parse_twse_company(rows: list[dict[str, Any]]) -> dict[str, str]:
    rows = [_strip_keys(r) for r in rows]
    return {str(r.get("公司代號", "")).strip(): str(r.get("產業別", "")).strip().zfill(2) for r in rows}


def parse_tpex_company(rows: list[dict[str, Any]]) -> dict[str, str]:
    return {
        str(r.get("SecuritiesCompanyCode", "")).strip(): str(r.get("SecuritiesIndustryCode", "")).strip().zfill(2)
        for r in rows
    }


def parse_revenue(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """上市、上櫃欄位相同。同一家公司有多期時取最新一期。"""
    out: dict[str, dict[str, Any]] = {}
    for r in (_strip_keys(r) for r in rows):
        code = str(r.get("公司代號", "")).strip()
        ym = str(r.get("資料年月", "")).strip()
        if not code or not ym.isdigit():
            continue
        month = roc_month(ym)
        if code in out and out[code]["revenue_month"] >= month:
            continue
        out[code] = {
            "revenue_yoy_pct": _round(clean_number(r.get("營業收入-去年同月增減(%)")), 2),
            "revenue_month": month,
        }
    return out


def _round(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits)


# ---------- 重大訊息 ----------


def parse_announcements(rows: list[dict[str, Any]], code_key: str, name_key: str) -> list[dict[str, Any]]:
    out = []
    for r in (_strip_keys(r) for r in rows):
        code = str(r.get(code_key, "")).strip()
        raw_date = str(r.get("發言日期", "")).strip()
        raw_time = str(r.get("發言時間", "")).strip().zfill(6)
        if not code or not raw_date:
            continue
        day = roc_to_date(raw_date)
        ann_id = f"{code}-{day.strftime('%Y%m%d')}-{raw_time}"
        occurred = str(r.get("事實發生日", "")).strip()
        out.append(
            {
                "id": ann_id,
                "symbol": code,
                "name": str(r.get(name_key, "")).strip(),
                "date": day.isoformat(),
                "time": f"{raw_time[:2]}:{raw_time[2:4]}:{raw_time[4:]}",
                "subject": _one_line(r.get("主旨")),
                "clause": str(r.get("符合條款", "")).strip(),
                "occurredDate": roc_to_date(occurred).isoformat() if occurred.isdigit() else None,
                "description": str(r.get("說明", "")).replace("\r\n", "\n").strip(),
            }
        )
    return out


def parse_twse_announcements(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return parse_announcements(rows, "公司代號", "公司名稱")


def parse_tpex_announcements(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return parse_announcements(rows, "SecuritiesCompanyCode", "CompanyName")


def _one_line(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


# ---------- 休市日 ----------

_TRADING_MARKERS = ("開始交易", "最後交易")


def parse_holidays(rows: list[dict[str, Any]]) -> list[str]:
    """名稱含「開始交易」「最後交易」的是交易日，其餘（含只辦結算交割的無交易日）都算休市。"""
    days = set()
    for r in rows:
        name = str(r.get("Name", ""))
        raw = str(r.get("Date", "")).strip()
        if not raw.isdigit() or any(m in name for m in _TRADING_MARKERS):
            continue
        days.add(roc_to_date(raw).isoformat())
    return sorted(days)


def merge_holidays(existing: list[str], fetched: list[str]) -> list[str]:
    """API 只提供當年度清單；以抓到的年份為準，其他年份保留舊資料。"""
    years = {d[:4] for d in fetched}
    kept = [d for d in existing if d[:4] not in years]
    return sorted(set(kept) | set(fetched))


# ---------- 大盤指數 ----------

TAIEX_NAME = "發行量加權股價指數"


def parse_twse_index(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    for r in rows:
        if str(r.get("指數", "")).strip() != TAIEX_NAME:
            continue
        sign = -1 if str(r.get("漲跌", "")).strip() == "-" else 1
        points = clean_number(r.get("漲跌點數"))
        pct = clean_number(r.get("漲跌百分比"))
        return {
            "code": "TAIEX",
            "name": "加權指數",
            "date": roc_to_date(str(r.get("日期"))).isoformat(),
            "close": clean_number(r.get("收盤指數")),
            "change": None if points is None else round(sign * abs(points), 2),
            "changePct": None if pct is None else round(sign * abs(pct), 2),
        }
    return None


def parse_tpex_index(rows: list[dict[str, Any]], day: date) -> dict[str, Any] | None:
    for r in rows:
        raw = str(r.get("Date", "")).strip()
        if not raw.isdigit() or compact_to_date(raw) != day:
            continue
        close = clean_number(r.get("Close"))
        change = clean_number(r.get("Change"))
        pct = change_pct(close, change)
        return {
            "code": "TPEX",
            "name": "櫃買指數",
            "date": day.isoformat(),
            "close": close,
            "change": change,
            "changePct": pct,
        }
    return None


# ---------- 組合 ----------

_CARRY_FIELDS = ("pe", "dividend_yield", "pb")
_REVENUE_FIELDS = ("revenue_yoy_pct", "revenue_month")


def build_daily_rows(
    day_rows: dict[str, dict[str, Any]],
    *,
    valuation: dict[str, dict[str, Any]] | None,
    industries: dict[str, str] | None,
    revenue: dict[str, dict[str, Any]] | None,
    news_counts: dict[str, int],
    announcement_counts: dict[str, int],
    previous: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """組成 §7.3 的日資料。估值、產業、營收來源失敗（傳入 None）時沿用前一日的值。"""
    out = []
    for code in sorted(day_rows):
        base = day_rows[code]
        prev = previous.get(code, {})
        row = dict(base)
        row["change_pct"] = change_pct(base["close"], base["change"])

        if base["is_etf"]:
            row["industry"] = "00"
        elif industries is not None and code in industries:
            row["industry"] = industries[code]
        else:
            row["industry"] = prev.get("industry")

        val = valuation.get(code) if valuation is not None else None
        for f in _CARRY_FIELDS:
            row[f] = val.get(f) if val is not None else (prev.get(f) if valuation is None else None)

        rev = revenue.get(code) if revenue is not None else None
        for f in _REVENUE_FIELDS:
            row[f] = rev.get(f) if rev is not None else (prev.get(f) if revenue is None else None)

        row["news_count"] = news_counts.get(code, 0)
        row["announcement_count"] = announcement_counts.get(code, 0)
        out.append(row)
    return out
