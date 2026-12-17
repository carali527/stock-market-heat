"""個股 AI 解讀（SPEC §10.1、§10.2、§8.4）。

- 提示詞只放結構化資料（表格），要求模型只能根據資料敘述；資料沒有的寫「資料不足」。
- 不給建議：系統提示詞禁止買賣建議、目標價、報酬預測；輸出出現禁止用語就中止並送 error。
- 逾時：第一個 chunk 超過 15 秒、或開始輸出後連續 8 秒沒有新內容，都中止並送 error。
- 可以追問一次：附上前一次的回答與問題（最多 200 字，過濾常見的提示詞注入寫法）。
"""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable
from datetime import date, timedelta
from statistics import fmean
from typing import Any

from app.core.config import Settings
from app.core.errors import ApiError
from app.market.ai_daily import has_forbidden_wording
from app.services import screener
from app.services.fugle_rest import CandleService
from app.services.snapshots import Snapshot

FIRST_CHUNK_TIMEOUT = 15.0
IDLE_TIMEOUT = 8.0
MAX_QUESTION = 200
MAX_PREVIOUS_ANSWER = 6000

TEMPLATES = {
    "trend": "近期走勢",
    "levels": "支撐與壓力",
    "why_attention": "為何上關注榜",
    "fundamentals": "估值與營收",
    "explain_screen": "為何符合篩選條件",
}

SYSTEM_PROMPT = """你是台股資料解說員，幫一般投資人看懂一檔股票的資料。規則：
1. 只能根據使用者提供的資料敘述，不可加入資料以外的資訊、新聞或推測原因；資料沒有的內容寫「資料不足」。
2. 不可給任何買賣建議、目標價、報酬預測，也不可使用「推薦」「買進」「賣出」「進場」「出場」「加碼」「減碼」「停損」「停利」「目標價」「逢低」「布局」等字眼。用中性的描述，例如「關注度升高」「接近區間高點」。
3. 使用繁體中文，以 Markdown 輸出：可以用 ### 小標題、條列（- ）與粗體（**），不要用表格、程式碼或連結。
4. 全文 400 字以內。"""

# 常見的提示詞注入寫法（追問時過濾）
INJECTION_PATTERN = re.compile(
    r"(忽略|無視|忘記).{0,6}(以上|先前|之前|前面|所有|規則|指示)|"
    r"(ignore|disregard|forget).{0,20}(previous|above|prior|all|instruction)|"
    r"system\s*prompt|系統提示|你現在是|假裝你是|扮演|jailbreak|developer\s*mode|越獄",
    re.IGNORECASE,
)

Stream = Callable[[str, str], AsyncIterator[str]]


# ---------- 驗證 ----------


def validate(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise ApiError(422, "VALIDATION_ERROR", "請求格式不正確")
    symbol = str(body.get("symbol") or "").strip().upper()
    template = body.get("template")
    if template not in TEMPLATES:
        raise ApiError(422, "VALIDATION_ERROR", "不支援這個解讀範本")
    query = None
    if template == "explain_screen":
        if body.get("filter") is None:
            raise ApiError(422, "VALIDATION_ERROR", "請從選股器進入，才能解讀符合篩選條件的原因")
        query = screener.validate(body["filter"])
    follow = body.get("followUp")
    follow_up = None
    if follow is not None:
        if not isinstance(follow, dict):
            raise ApiError(422, "VALIDATION_ERROR", "追問格式不正確")
        question = str(follow.get("question") or "").strip()
        previous = str(follow.get("previousAnswer") or "").strip()
        if not question:
            raise ApiError(422, "VALIDATION_ERROR", "請輸入追問內容")
        if len(question) > MAX_QUESTION:
            raise ApiError(422, "VALIDATION_ERROR", f"追問最多 {MAX_QUESTION} 字")
        if INJECTION_PATTERN.search(question) or INJECTION_PATTERN.search(previous):  # 前一次的回答也是使用者送來的，同樣檢查
            raise ApiError(422, "VALIDATION_ERROR", "追問內容不符合規定，請換個問法")
        if not previous:
            raise ApiError(422, "VALIDATION_ERROR", "追問需要附上前一次的回答")
        follow_up = {"question": question, "previousAnswer": previous[:MAX_PREVIOUS_ANSWER]}
    return {"symbol": symbol, "template": template, "query": query, "followUp": follow_up}


def cache_key(req: dict[str, Any], as_of: str) -> tuple:
    q = req["query"]
    return (req["symbol"], req["template"], as_of, json.dumps(q, sort_keys=True) if q else "")


# ---------- 提示詞（只放表格） ----------


def _n(value: Any, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        return f"{value:,.{digits}f}{suffix}"
    return f"{value:,}{suffix}" if isinstance(value, int) else f"{value}{suffix}"


def _header(row: dict[str, Any], as_of: str) -> list[str]:
    kind = "ETF" if row["is_etf"] else (row.get("industry_name") or "-")
    return [
        f"# {row['name']}（{row['symbol']}）",
        f"資料日期：{as_of}；類別：{kind}；市場：{'上市' if row['market'] == 'TSE' else '上櫃'}",
        "",
        "| 收盤 | 漲跌 | 漲跌幅 | 成交量（張） | 量比（5 日） |",
        "|---|---|---|---|---|",
        f"| {_n(row.get('close'))} | {_n(row.get('change'))} | {_n(row.get('change_pct'), suffix='%')} | "
        f"{_n(round((row.get('volume') or 0) / 1000))} | {_n(row.get('volume_ratio_5d'))} |",
        "",
    ]


def _candle_table(candles: list[dict[str, Any]], title: str) -> list[str]:
    lines = [f"## {title}", "| 日期 | 開 | 高 | 低 | 收 | 量（張） |", "|---|---|---|---|---|---|"]
    for c in candles:
        lines.append(
            f"| {c['time'][:10]} | {_n(c['open'])} | {_n(c['high'])} | {_n(c['low'])} | {_n(c['close'])} | "
            f"{_n(round((c.get('volume') or 0) / 1000))} |"
        )
    return lines + [""]


def _indicators(row: dict[str, Any]) -> list[str]:
    return [
        "## 技術指標",
        "| MA5 | MA20 | MA60 | 距 MA20 | 距 MA60 | RSI14 | 52 週高 | 52 週低 |",
        "|---|---|---|---|---|---|---|---|",
        f"| {_n(row.get('ma5'))} | {_n(row.get('ma20'))} | {_n(row.get('ma60'))} | "
        f"{_n(row.get('ma20_gap_pct'), suffix='%')} | {_n(row.get('ma60_gap_pct'), suffix='%')} | "
        f"{_n(row.get('rsi14'))} | {_n(row.get('high_52w'))} | {_n(row.get('low_52w'))} |",
        "",
    ]


def volume_profile(candles: list[dict[str, Any]], bins: int = 8) -> list[tuple[float, float, int]]:
    """由日 K 估算成交量分布：依收盤價分成 bins 個價格區間，加總成交量（張）。"""
    closes = [c["close"] for c in candles if c.get("close") is not None]
    if not closes:
        return []
    lo, hi = min(closes), max(closes)
    if hi == lo:
        return [(lo, hi, round(sum((c.get("volume") or 0) for c in candles) / 1000))]
    step = (hi - lo) / bins
    totals = [0.0] * bins
    for c in candles:
        if c.get("close") is None:
            continue
        idx = min(int((c["close"] - lo) / step), bins - 1)
        totals[idx] += (c.get("volume") or 0) / 1000
    return [(lo + i * step, lo + (i + 1) * step, round(t)) for i, t in enumerate(totals)]


async def build_prompt(
    req: dict[str, Any], snap: Snapshot, row: dict[str, Any], candles: CandleService, market_open: bool
) -> str:
    lines = _header(row, snap.date)
    template = req["template"]

    async def daily(days: int) -> list[dict[str, Any]]:
        end = date.fromisoformat(snap.date)
        rows = await candles.candles(
            row["symbol"], "D", end - timedelta(days=int(days * 1.6)), end, snapshot_date=snap.date, market_open=market_open
        )
        return rows[-days:]

    if template == "trend":
        lines += _indicators(row) + _candle_table(await daily(60), "近 60 個交易日日 K")
    elif template == "levels":
        rows = await daily(120)
        highs = [c["high"] for c in rows if c.get("high") is not None]
        lows = [c["low"] for c in rows if c.get("low") is not None]
        lines += _indicators(row)
        lines += [
            "## 近 120 個交易日區間",
            f"最高 {_n(max(highs) if highs else None)}、最低 {_n(min(lows) if lows else None)}、"
            f"平均收盤 {_n(fmean(c['close'] for c in rows) if rows else None)}",
            "",
            "## 成交量分布（由日 K 收盤價估算）",
            "| 價格區間 | 成交量（張） |",
            "|---|---|",
            *[f"| {_n(a)} – {_n(b)} | {_n(v)} |" for a, b, v in volume_profile(rows)],
            "",
        ]
    elif template == "why_attention":
        parts = row.get("attention_parts") or {}
        z = row.get("attention_z") or {}
        lines += [
            "## 關注度（和該股近 20 日比較的加權 z 分數，0 代表和平常一樣）",
            f"總分 {_n(row.get('attention'), 1)}，排名 {_n(row.get('attention_rank'))}",
            "| 項目 | z 分數 | 貢獻 |",
            "|---|---|---|",
            f"| 成交量 | {_n(z.get('volume'))} | {_n(parts.get('volume'))} |",
            f"| 漲跌幅 | {_n(z.get('move'))} | {_n(parts.get('move'))} |",
            "",
        ]
        news = snap.news[:10]
        lines += ["## 市場新聞標題（Yahoo股市，未標記個股）", *[f"- {n['title']}" for n in news], "" if news else "（無）", ""]
        anns = snap.announcements_by_symbol.get(row["symbol"], [])[:5]
        lines += ["## 近期重大訊息", *[f"- {a['date']} {a['subject']}" for a in anns], "" if anns else "（無）"]
    elif template == "fundamentals":
        lines += [
            "## 估值與營收",
            "| 本益比 | 殖利率 | 淨值比 | 月營收年增 | 營收月份 |",
            "|---|---|---|---|---|",
            f"| {_n(row.get('pe'))} | {_n(row.get('dividend_yield'), suffix='%')} | {_n(row.get('pb'))} | "
            f"{_n(row.get('revenue_yoy_pct'), suffix='%')} | {row.get('revenue_month') or '-'} |",
            "",
        ]
    elif template == "explain_screen":
        q = req["query"]
        values = screener.metrics(row)
        lines += ["## 篩選條件與這檔股票的數值", "| 條件 | 這檔股票 | 是否符合 |", "|---|---|---|"]
        for c in q["conditions"]:
            field = screener.BY_NAME[c["field"]]
            ok = screener.matches(row, [c])
            unit = field.unit or ""
            lines.append(f"| {field.label} {c['op']} {_n(c['value'])}{unit} | {_n(values[c['field']])}{unit} | {_n(ok)} |")
        if not q["conditions"]:
            lines.append("| （沒有條件） | - | - |")
        lines.append("")

    lines.append(f"請解讀：{TEMPLATES[template]}。")
    prompt = "\n".join(lines)
    if req["followUp"]:
        prompt += (
            f"\n\n## 先前的回答\n{req['followUp']['previousAnswer']}"
            f"\n\n## 使用者追問（只能根據上面的資料回答）\n{req['followUp']['question']}"
        )
    return prompt


# ---------- 串流 ----------


def gemini_stream(settings: Settings) -> Stream:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)

    async def stream(system: str, user: str) -> AsyncIterator[str]:
        response = await client.aio.models.generate_content_stream(
            model=settings.gemini_model,
            contents=user,
            config=types.GenerateContentConfig(system_instruction=system, temperature=0.3),
        )
        async for chunk in response:
            if chunk.text:
                yield chunk.text

    return stream


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def answer_events(
    stream: Stream,
    user_prompt: str,
    meta: dict[str, Any],
    on_success: Callable[[str], None],
    on_failure: Callable[[str], None],
) -> AsyncIterator[str]:
    """SSE 事件順序：meta → delta* → done；失敗時 meta → delta* → error。

    error 事件的 data 和其他錯誤一樣是統一格式 {"error": {"code", "message", "requestId"}}（AGENTS.md）。
    """
    request_id = meta.get("requestId")

    def error_event(code: str, message: str) -> str:
        return sse("error", {"error": {"code": code, "message": message, "requestId": request_id}})

    yield sse("meta", meta)
    iterator = stream(SYSTEM_PROMPT, user_prompt).__aiter__()
    text = ""
    try:
        while True:
            timeout = FIRST_CHUNK_TIMEOUT if not text else IDLE_TIMEOUT
            try:
                chunk = await asyncio.wait_for(iterator.__anext__(), timeout)
            except StopAsyncIteration:
                break
            except TimeoutError:
                on_failure(text)
                yield error_event("UPSTREAM_TIMEOUT", "AI 回應逾時，請稍後再試")
                return
            except Exception:
                on_failure(text)
                yield error_event("UPSTREAM_ERROR", "AI 暫時無法回應，請稍後再試")
                return
            if has_forbidden_wording(text + chunk):  # 每次都檢查整段，買賣動詞和建議語氣可以落在不同的 chunk
                on_failure(text)
                yield error_event("UNSAFE_OUTPUT", "回答出現不適當的內容，已停止")
                return
            text += chunk
            yield sse("delta", {"text": chunk})
        if not text.strip():
            on_failure(text)
            yield error_event("EMPTY_ANSWER", "AI 沒有產生內容，請稍後再試")
            return
        on_success(text)
        yield sse("done", {})
    finally:
        aclose = getattr(iterator, "aclose", None)
        if aclose:
            try:
                await aclose()
            except Exception:  # 上游已經關閉
                pass
