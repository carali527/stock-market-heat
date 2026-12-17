"""Yahoo股市財經新聞 RSS（SPEC §5.3）。只保存標題與原文連結，不保存內文或摘要。

條款：個人與非營利、非商業用途可免費使用；顯示時要標示「Yahoo股市」、不修改標題，Yahoo 可隨時要求停止。
新聞沒有股票代碼標記，所以只用來顯示新聞列表，不參與關注度計算（ADR 0016）。
"""

import hashlib
from email.utils import parsedate_to_datetime
from typing import Any
from xml.etree import ElementTree

import httpx2 as httpx

from app.market.sources.http import get_text

URL = "https://tw.stock.yahoo.com/rss?category=tw-market"


def news_id(link: str) -> str:
    return hashlib.sha1(link.encode("utf-8")).hexdigest()[:16]


def fetch(client: httpx.Client) -> list[dict[str, Any]]:
    """抓取台股動態 RSS，回傳 `{newsId, title, url, publishAt}`，新到舊。"""
    return parse(get_text(client, URL))


def parse(xml_text: str) -> list[dict[str, Any]]:
    root = ElementTree.fromstring(xml_text)
    seen: dict[str, dict[str, Any]] = {}
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        if not title or not link or not pub or not link.startswith("https://"):  # 只保留 https 連結，避免 javascript: 之類的網址被前端當成 href
            continue
        nid = news_id(link)
        if nid in seen:
            continue
        seen[nid] = {
            "newsId": nid,
            "title": title,  # 不修改標題（使用條款）
            "url": link,
            "publishAt": int(parsedate_to_datetime(pub).timestamp()),
        }
    return sorted(seen.values(), key=lambda n: (n["publishAt"], n["newsId"]), reverse=True)

