"""市場解讀（SPEC §7.1 第 6 步、§10.1、§10.3）。由 daily Job 在快照完成後產生一次。

失敗時不影響快照，寫入 `status: failed`，首頁顯示「解讀暫時無法產生」。
"""

import json
import logging
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from app.core.config import Settings
from app.core.timeutil import TAIPEI

log = logging.getLogger(__name__)

SECTION_TITLES = ("整體", "產業", "關注焦點", "留意事項")

# 只要出現就視為給了建議，整份作廢（SPEC §10.1）
FORBIDDEN_TERMS = ("推薦", "目標價", "停損", "停利", "逢低")
# 這些詞在財經描述裡也常是中性用法（「資金進場」「產業布局」「外資加碼」）。
# 只有緊接在建議語氣之後才算違規，例如「建議布局」「可以進場」「適合分批買進」。
ADVISORY_TERMS = ("買進", "賣出", "加碼", "減碼", "進場", "出場", "布局")
ADVISORY_CUES = ("建議", "可以", "可再", "適合", "值得", "應該", "不妨", "考慮")  # 不用單字「應」「可」「宜」：會誤傷「反應」「可能」「便宜」
ADVISORY_PATTERN = re.compile(
    "(?:" + "|".join(ADVISORY_CUES) + r")[^。！？；;，,\n]{0,2}(?:" + "|".join(ADVISORY_TERMS) + ")"
)

SYSTEM_PROMPT = """你是台股盤後資料的解說員。規則：
1. 只能根據使用者提供的表格資料敘述，不可加入表格以外的資訊、新聞或推測原因。資料不足的地方寫「資料不足」。
2. 不可給任何買賣建議、目標價、報酬預測，也不可使用「推薦」「買進」「賣出」「進場」等字眼。用「關注度」「成交值」「漲跌幅」這類中性描述。
3. 使用繁體中文。四段合計 300 到 500 字：每段 2 到 3 句、約 80 到 120 字，只挑最重要的數字，不要逐一列舉所有個股。
4. 只輸出 JSON：{"sections":[{"title":"整體","text":"..."},{"title":"產業","text":"..."},{"title":"關注焦點","text":"..."},{"title":"留意事項","text":"..."}]}，四段的 title 和順序固定。"""

Generate = Callable[[str, str], str]  # (system_prompt, user_prompt) -> 模型輸出文字


def _fmt(value: Any, suffix: str = "", digits: int = 2) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:+.{digits}f}{suffix}" if suffix == "%" else f"{value:.{digits}f}{suffix}"
    return f"{value}{suffix}"


def build_prompt(snapshot: dict[str, Any]) -> str:
    rows = {r["symbol"]: r for r in snapshot["rows"]}
    lines = [f"資料日期：{snapshot['date']}", "", "## 大盤", "| 指數 | 收盤 | 漲跌幅 |", "|---|---|---|"]
    for idx in snapshot["indices"]:
        lines.append(f"| {idx['name']} | {_fmt(idx['close'])} | {_fmt(idx['changePct'], '%')} |")

    b = snapshot["breadth"]
    lines += [
        "",
        f"上漲 {b['up']} 家、下跌 {b['down']} 家、平盤 {b['flat']} 家（不含 ETF）。",
        f"總成交值 {snapshot['totalValue'] / 1e8:,.0f} 億元，和前 5 日平均相比 {_fmt(snapshot['totalValueVs5dPct'], '%')}。",
        "",
        "## 產業熱度（成交值占比前 5）",
        "| 產業 | 平均漲跌幅 | 成交值占比 | 成交值比 5 日均 | 上漲家數比例 |",
        "|---|---|---|---|---|",
    ]
    for i in snapshot["industries"][:5]:
        lines.append(
            f"| {i['name']} | {_fmt(i['changePct'], '%')} | {_fmt(i['valueShare'], '%').lstrip('+')} | "
            f"{_fmt(i['valueVs5d'], ' 倍')} | {_fmt((i['upRatio'] or 0) * 100, '%').lstrip('+')} |"
        )

    lines += [
        "",
        "## 關注度前 10（和該股近 20 日比較的 z 分數，0 代表和平常一樣）",
        "| 名稱 | 代碼 | 產業 | 漲跌幅 | 量比 | 關注度 | 量能貢獻 | 漲跌貢獻 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for symbol in snapshot["attentionTop"][:10]:
        r = rows[symbol]
        p = r["attention_parts"] or {}
        lines.append(
            f"| {r['name']} | {symbol} | {r.get('industry_name') or '-'} | {_fmt(r['change_pct'], '%')} | "
            f"{_fmt(r['volume_ratio_5d'])} | {_fmt(r['attention'], digits=1)} | "
            f"{_fmt(p.get('volume'), digits=1)} | {_fmt(p.get('move'), digits=1)} |"
        )

    for key, title in (("gainers", "漲幅前 5"), ("losers", "跌幅前 5")):
        lines += ["", f"## {title}", "| 名稱 | 代碼 | 漲跌幅 |", "|---|---|---|"]
        for symbol in snapshot["rankings"][key][:5]:
            r = rows[symbol]
            lines.append(f"| {r['name']} | {symbol} | {_fmt(r['change_pct'], '%')} |")

    if snapshot.get("newsDegraded"):
        lines += ["", "注意：新聞列表無法取得（不影響關注度）。"]
    return "\n".join(lines)


def find_forbidden(text: str) -> list[str]:
    """文字裡命中的禁止用語（SPEC §10.1）；沒有命中就是空的。"""
    return [t for t in FORBIDDEN_TERMS if t in text] + ADVISORY_PATTERN.findall(text)


def has_forbidden_wording(text: str) -> bool:
    return bool(find_forbidden(text))


def parse_sections(text: str) -> list[dict[str, str]]:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    data = json.loads(text)
    sections = data["sections"] if isinstance(data, dict) else data
    out = [{"title": str(s["title"]).strip(), "text": str(s["text"]).strip()} for s in sections]
    if tuple(s["title"] for s in out) != SECTION_TITLES or not all(s["text"] for s in out):
        raise ValueError("段落標題或內容不符合格式")
    hits = [h for s in out for h in find_forbidden(s["text"])]  # 逐段檢查，不跨段拼接
    if hits:
        raise ValueError(f"輸出包含禁止用語：{hits}")
    return out


def gemini_generator(settings: Settings) -> Generate:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)

    def generate(system_prompt: str, user_prompt: str) -> str:
        res = client.models.generate_content(
            model=settings.gemini_model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                temperature=0.3,
            ),
        )
        return res.text or ""

    return generate


def generate_market_daily(snapshot: dict[str, Any], generate: Generate | None, model: str = "") -> dict[str, Any]:
    result: dict[str, Any] = {
        "date": snapshot["date"],
        "generatedAt": datetime.now(TAIPEI).isoformat(timespec="seconds"),
        "model": model,
    }
    if generate is None:
        return {**result, "status": "failed", "reason": "未設定 GEMINI_API_KEY 或 GEMINI_MODEL"}
    try:
        sections = parse_sections(generate(SYSTEM_PROMPT, build_prompt(snapshot)))
    except Exception as exc:  # 任何失敗都不影響快照
        log.warning("market daily AI failed: %s", exc)
        return {**result, "status": "failed", "reason": str(exc)[:200]}
    return {**result, "status": "ready", "sections": sections}
