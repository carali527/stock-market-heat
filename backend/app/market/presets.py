"""預設策略（SPEC §7.5）與條件判斷。條件只能 AND 組合；欄位值為 None 時視為不符合。"""

import json
import operator
from functools import cache
from pathlib import Path
from typing import Any

PRESETS_FILE = Path(__file__).with_name("presets.json")

OPS = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
}


@cache
def load_presets() -> tuple[dict[str, Any], ...]:
    return tuple(json.loads(PRESETS_FILE.read_text(encoding="utf-8")))


def matches(row: dict[str, Any], conditions: list[dict[str, Any]]) -> bool:
    for cond in conditions:
        value = row.get(cond["field"])
        if value is None:
            return False
        if not OPS[cond["op"]](value, cond["value"]):
            return False
    return True


def matched_presets(row: dict[str, Any], presets: tuple[dict[str, Any], ...] | None = None) -> list[str]:
    presets = presets if presets is not None else load_presets()
    return [p["id"] for p in presets if matches(row, p["conditions"])]
