"""選股器（SPEC §3.3、§8.2）：欄位白名單、條件驗證、在記憶體中篩選最新一天的快照。

- 條件只能 AND 組合，最多 10 個；limit 最多 200；includeEtf 預設 false。
- 驗證失敗回 422，訊息指出是哪個條件錯了（中文）。
- 回應的每一列除了 StockRow，另外帶 `metrics`：所有篩選欄位的數值，
  讓前端可以顯示「為什麼符合」。
- 成交值以「億元」、成交量以「張」比較與顯示，使用者輸入的門檻才直覺。
"""

from dataclasses import dataclass
from typing import Any

from app.core.errors import ApiError
from app.market.presets import OPS, load_presets

NUMBER_OPS = [">", ">=", "<", "<=", "==", "!="]
BOOL_OPS = ["==", "!="]
MAX_CONDITIONS = 10
MAX_LIMIT = 200
DEFAULT_LIMIT = 100
MARKETS = ("TSE", "OTC")


@dataclass(frozen=True)
class Field:
    field: str
    label: str
    type: str  # number | boolean
    unit: str | None = None
    scale: float = 1.0  # 快照數值 × scale = 顯示與比較用的數值

    @property
    def ops(self) -> list[str]:
        return BOOL_OPS if self.type == "boolean" else NUMBER_OPS

    def value(self, row: dict[str, Any]) -> Any:
        raw = row.get(self.field)
        if raw is None:
            return None
        if self.type == "boolean":
            return bool(raw)
        return round(raw * self.scale, 4) if self.scale != 1.0 else raw


FIELDS: tuple[Field, ...] = (
    Field("close", "收盤價", "number", "元"),
    Field("change_pct", "漲跌幅", "number", "%"),
    Field("volume", "成交量", "number", "張", 0.001),
    Field("value", "成交值", "number", "億元", 1e-8),
    Field("volume_ratio_5d", "量比（5 日）", "number", "倍"),
    Field("attention", "關注度", "number"),
    Field("rsi14", "RSI14", "number"),
    Field("ma20_gap_pct", "距 MA20", "number", "%"),
    Field("ma60_gap_pct", "距 MA60", "number", "%"),
    Field("pe", "本益比", "number", "倍"),
    Field("dividend_yield", "殖利率", "number", "%"),
    Field("pb", "淨值比", "number", "倍"),
    Field("revenue_yoy_pct", "月營收年增", "number", "%"),
    Field("cross_above_ma20", "突破月線（MA20）", "boolean"),
    Field("cross_above_ma60", "突破季線（MA60）", "boolean"),
    Field("is_new_high_52w", "52 週新高", "boolean"),
)
BY_NAME = {f.field: f for f in FIELDS}


def fields_payload() -> dict[str, Any]:
    return {
        "fields": [
            {"field": f.field, "label": f.label, "type": f.type, "ops": f.ops, **({"unit": f.unit} if f.unit else {})}
            for f in FIELDS
        ],
        "presets": [
            {
                "id": p["id"],
                "name": p["name"],
                "tag": p["tag"],
                "description": p["description"],
                "filter": preset_filter(p),
            }
            for p in load_presets()
        ],
    }


def preset_filter(preset: dict[str, Any]) -> dict[str, Any]:
    """預設策略 → 可以直接送給 POST /api/screener 的條件。"""
    return {
        "market": list(MARKETS),
        "industry": [],
        "includeEtf": False,
        "conditions": [dict(c) for c in preset["conditions"]],
        "sort": {"field": "attention", "dir": "desc"},
        "limit": MAX_LIMIT,
    }


# ---------- 驗證 ----------


def _fail(message: str) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", message)


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise _fail("篩選條件格式不正確")

    market = body.get("market", list(MARKETS))
    if not isinstance(market, list) or not market or any(m not in MARKETS for m in market):
        raise _fail("請至少選擇一個市場（上市或上櫃）")

    industry = body.get("industry", [])
    if not isinstance(industry, list) or any(not isinstance(i, str) for i in industry):
        raise _fail("產業條件格式不正確")

    include_etf = body.get("includeEtf", False)
    if not isinstance(include_etf, bool):
        raise _fail("「包含 ETF」必須是開或關")

    conditions = body.get("conditions", [])
    if not isinstance(conditions, list):
        raise _fail("條件格式不正確")
    if len(conditions) > MAX_CONDITIONS:
        raise _fail(f"條件最多 {MAX_CONDITIONS} 個")
    clean = []
    for i, c in enumerate(conditions, start=1):
        if not isinstance(c, dict):
            raise _fail(f"第 {i} 個條件格式不正確")
        field = BY_NAME.get(c.get("field"))
        if field is None:
            raise _fail(f"第 {i} 個條件的欄位不存在：{c.get('field')}")
        op = c.get("op")
        if op not in field.ops:
            raise _fail(f"第 {i} 個條件：「{field.label}」不支援運算子 {op}")
        value = c.get("value")
        if field.type == "boolean" and not isinstance(value, bool):
            raise _fail(f"第 {i} 個條件：「{field.label}」的值必須是「是」或「否」")
        if field.type == "number" and not _is_number(value):
            raise _fail(f"第 {i} 個條件：「{field.label}」的值必須是數字")
        clean.append({"field": field.field, "op": op, "value": value})

    sort = body.get("sort") or {"field": "attention", "dir": "desc"}
    if (
        not isinstance(sort, dict)
        or sort.get("field") not in BY_NAME
        or sort.get("dir", "desc") not in ("asc", "desc")
    ):
        raise _fail("排序欄位不正確")

    limit = body.get("limit", DEFAULT_LIMIT)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_LIMIT:
        raise _fail(f"筆數上限必須介於 1 到 {MAX_LIMIT}")

    return {
        "market": market,
        "industry": industry,
        "includeEtf": include_etf,
        "conditions": clean,
        "sort": {"field": sort["field"], "dir": sort.get("dir", "desc")},
        "limit": limit,
    }


# ---------- 執行 ----------


def metrics(row: dict[str, Any]) -> dict[str, Any]:
    return {f.field: f.value(row) for f in FIELDS}


def matches(row: dict[str, Any], conditions: list[dict[str, Any]]) -> bool:
    for c in conditions:
        value = BY_NAME[c["field"]].value(row)
        if value is None or not OPS[c["op"]](value, c["value"]):
            return False
    return True


def matched_presets(row: dict[str, Any], presets: tuple[dict[str, Any], ...] | None = None) -> list[str]:
    """符合哪些預設策略。和選股器用同一套比對（含單位換算），標籤和選股結果才會一致。"""
    presets = presets if presets is not None else load_presets()
    return [p["id"] for p in presets if matches(row, p["conditions"])]


def run(rows: list[dict[str, Any]], query: dict[str, Any]) -> tuple[int, list[dict[str, Any]]]:
    markets = set(query["market"])
    industries = set(query["industry"])
    hits = [
        r
        for r in rows
        if r["market"] in markets
        and (query["includeEtf"] or not r["is_etf"])
        and (not industries or r.get("industry") in industries)
        and matches(r, query["conditions"])
    ]
    field = BY_NAME[query["sort"]["field"]]
    desc = query["sort"]["dir"] == "desc"
    with_value = [r for r in hits if field.value(r) is not None]
    without = [r for r in hits if field.value(r) is None]  # 沒有數值的一律排最後
    with_value.sort(key=lambda r: (field.value(r), r["symbol"]), reverse=desc)
    ordered = with_value + sorted(without, key=lambda r: r["symbol"])
    return len(hits), ordered[: query["limit"]]
