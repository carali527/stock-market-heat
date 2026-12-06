"""自然語言轉篩選條件（SPEC §8.4 `POST /api/ai/screener-from-text`、M7）。

- 提示詞只列出欄位白名單、運算子、單位與產業代碼，要求模型輸出 JSON。
- 輸出一律交給選股器的驗證（§8.2）；不合法時回 422 和中文提示，不會執行不合法的條件。
- 說明文字也檢查禁止用語（§10.1）。
- 存取控制與限流同 /api/ai/stock。
"""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.config import Settings
from app.core.errors import ApiError
from app.market.ai_daily import FORBIDDEN_TERMS
from app.services import screener
from app.services.ai_stock import INJECTION_PATTERN

MAX_TEXT = 200
TIMEOUT = 20.0
UNPARSEABLE = "沒辦法把這段描述轉成篩選條件，請換個說法，例如「爆量突破季線的半導體股」"

Generate = Callable[[str, str], Awaitable[str]]


def system_prompt(industries: dict[str, str]) -> str:
    fields = "\n".join(
        f"- {f.field}：{f.label}（{'是／否' if f.type == 'boolean' else '數字'}{'，單位 ' + f.unit if f.unit else ''}；運算子 {' '.join(f.ops)}）"
        for f in screener.FIELDS
    )
    inds = "、".join(f"{code}={name}" for code, name in sorted(industries.items()))
    return f"""你把使用者對台股選股的中文描述，轉成篩選條件 JSON。只能使用下面列出的欄位、運算子與產業代碼。

可用欄位：
{fields}

產業代碼：{inds}
市場代碼：TSE=上市、OTC=上櫃

常見說法的對應：
- 爆量：volume_ratio_5d >= 2
- 長紅、大漲：change_pct >= 3
- 突破季線：cross_above_ma60 == true；突破月線：cross_above_ma20 == true
- 創新高、52 週新高：is_new_high_52w == true
- 超賣：rsi14 <= 30；超買：rsi14 >= 70
- 高殖利率：dividend_yield >= 5
- 營收成長：revenue_yoy_pct >= 20
- 關注度高、熱門：attention >= 1.5
- 「最近」「今天」不需要轉成條件（資料就是最新一天）

輸出格式（只輸出 JSON，不要其他文字）：
{{"market": ["TSE","OTC"], "industry": [], "includeEtf": false,
  "conditions": [{{"field": "...", "op": ">=", "value": 2}}],
  "sort": {{"field": "attention", "dir": "desc"}},
  "explanation": "用一句繁體中文說明你如何理解這段描述"}}

規則：
1. 條件最多 10 個，只能是 AND。布林欄位的 value 只能是 true 或 false，數字欄位的 value 只能是數字。
2. 描述裡沒提到市場就用兩個市場；沒提到產業就給空陣列；沒提到 ETF 就 includeEtf=false。
3. 描述和選股無關、或無法用這些欄位表達時，輸出 {{"error": "unsupported"}}。
4. explanation 不可包含任何買賣建議或「推薦」「買進」「賣出」等字眼。"""


def validate_text(body: Any) -> str:
    if not isinstance(body, dict):
        raise ApiError(422, "VALIDATION_ERROR", "請求格式不正確")
    text = str(body.get("text") or "").strip()
    if not text:
        raise ApiError(422, "VALIDATION_ERROR", "請輸入想找的股票條件")
    if len(text) > MAX_TEXT:
        raise ApiError(422, "VALIDATION_ERROR", f"描述最多 {MAX_TEXT} 字")
    if INJECTION_PATTERN.search(text):
        raise ApiError(422, "VALIDATION_ERROR", "描述內容不符合規定，請換個說法")
    return text


def parse_output(raw: str) -> dict[str, Any]:
    """模型輸出 → 通過 §8.2 驗證的 filter 與說明；任何不合法都回 422（中文）。"""
    text = raw.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S)
    if fenced:
        text = fenced.group(1)
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ApiError(422, "VALIDATION_ERROR", UNPARSEABLE) from exc
    if not isinstance(data, dict) or "error" in data:
        raise ApiError(422, "VALIDATION_ERROR", UNPARSEABLE)
    explanation = str(data.pop("explanation", "") or "").strip()[:200]
    data["limit"] = screener.MAX_LIMIT
    try:
        flt = screener.validate(data)
    except ApiError as exc:
        raise ApiError(422, "VALIDATION_ERROR", f"AI 產生的條件不合法：{exc.message}。請換個說法") from exc
    if not flt["conditions"] and not flt["industry"]:
        raise ApiError(422, "VALIDATION_ERROR", UNPARSEABLE)
    if any(term in explanation for term in FORBIDDEN_TERMS):
        explanation = ""
    return {"filter": flt, "explanation": explanation or "已依描述轉成篩選條件。"}


def gemini_generate(settings: Settings) -> Generate:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)

    async def generate(system: str, user: str) -> str:
        res = await client.aio.models.generate_content(
            model=settings.gemini_model,
            contents=user,
            config=types.GenerateContentConfig(
                system_instruction=system, response_mime_type="application/json", temperature=0
            ),
        )
        return res.text or ""

    return generate


async def convert(generate: Generate, text: str, industries: dict[str, str]) -> dict[str, Any]:
    try:
        raw = await asyncio.wait_for(generate(system_prompt(industries), text), TIMEOUT)
    except TimeoutError as exc:
        raise ApiError(504, "UPSTREAM_TIMEOUT", "AI 回應逾時，請稍後再試") from exc
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(502, "UPSTREAM_ERROR", "AI 暫時無法回應，請稍後再試") from exc
    return parse_output(raw)
