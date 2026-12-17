"""結構化 JSON log（SPEC §11.3）：每行一個 JSON 物件，欄位包含 time、level、logger、message，
在請求內還會帶 requestId；呼叫 log 時用 `extra={"fields": {...}}` 可以附上額外欄位（例如 stage、latencyMs）。"""

import json
import logging
import sys
from datetime import datetime

from app.core.request_id import get_request_id
from app.core.timeutil import TAIPEI

_MARK = "_stock_market_heat_json"


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, TAIPEI).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = get_request_id()
        if request_id:
            out["requestId"] = request_id
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            out.update(fields)
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


def setup_logging() -> None:
    """把根 logger 接到 stdout 的 JSON 輸出。可以重複呼叫；httpx 的請求 log 只留警告以上，避免每次上游呼叫都寫一行。"""
    root = logging.getLogger()
    if any(getattr(h, _MARK, False) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    setattr(handler, _MARK, True)
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    for name in ("httpx", "httpx2"):
        logging.getLogger(name).setLevel(logging.WARNING)
