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


