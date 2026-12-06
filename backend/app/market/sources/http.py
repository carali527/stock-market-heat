"""外部資料來源共用的 HTTP client：固定、友善的 User-Agent，逾時與簡單重試（SPEC §5）。"""

import time
from typing import Any

import httpx2 as httpx

USER_AGENT = "stock-market-heat/0.1 (+daily snapshot job)"
TIMEOUT = httpx.Timeout(60.0, connect=10.0)


class SourceError(Exception):
    """單一來源抓取失敗。"""


def make_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=TIMEOUT,
        follow_redirects=True,
        transport=transport,
    )


def get_text(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    retries: int = 1,
) -> str:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            res = client.get(url, params=params, headers={"Accept": "application/xml, text/xml, */*"})
            if res.status_code >= 500 and attempt < retries:
                last = SourceError(f"HTTP {res.status_code}")
                time.sleep(2)
                continue
            res.raise_for_status()
            return res.text
        except httpx.HTTPError as exc:
            last = exc
            if attempt < retries:
                time.sleep(2)
    raise SourceError(f"{url}: {last}") from last


def get_json(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    retries: int = 1,
) -> Any:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            res = client.get(url, params=params, headers=headers)
            if res.status_code >= 500 and attempt < retries:
                last = SourceError(f"HTTP {res.status_code}")
                time.sleep(2)
                continue
            res.raise_for_status()
            return res.json()
        except (httpx.HTTPError, ValueError) as exc:
            last = exc
            if attempt < retries:
                time.sleep(2)
    raise SourceError(f"{url}: {last}") from last
