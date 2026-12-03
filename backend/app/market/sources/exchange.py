"""交易所 OpenAPI（SPEC §5.1）。只抓原始 JSON，解析在 normalize.py。"""

from typing import Any

import httpx2 as httpx

from app.market.sources.http import get_json

TWSE = "https://openapi.twse.com.tw/v1"
TPEX = "https://www.tpex.org.tw/openapi/v1"

# raw source 名稱（SPEC §7.2）→ URL
SOURCES: dict[str, str] = {
    "twse_day": f"{TWSE}/exchangeReport/STOCK_DAY_ALL",
    "twse_val": f"{TWSE}/exchangeReport/BWIBBU_ALL",
    "twse_co": f"{TWSE}/opendata/t187ap03_L",
    "twse_rev": f"{TWSE}/opendata/t187ap05_L",
    "twse_ann": f"{TWSE}/opendata/t187ap04_L",
    "tpex_day": f"{TPEX}/tpex_mainboard_daily_close_quotes",
    "tpex_val": f"{TPEX}/tpex_mainboard_peratio_analysis",
    "tpex_co": f"{TPEX}/mopsfin_t187ap03_O",
    "tpex_rev": f"{TPEX}/mopsfin_t187ap05_O",
    "tpex_ann": f"{TPEX}/mopsfin_t187ap04_O",
    "holidays": f"{TWSE}/holidaySchedule/holidaySchedule",
    "twse_index": f"{TWSE}/exchangeReport/MI_INDEX",
    "tpex_index": f"{TPEX}/tpex_index",
}


def fetch(client: httpx.Client, source: str) -> list[dict[str, Any]]:
    data = get_json(client, SOURCES[source])
    if not isinstance(data, list):
        raise ValueError(f"{source} 回應格式不是陣列")
    return data
