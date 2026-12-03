"""`/robots.txt`、`/sitemap.xml`（SPEC §8.5、§8.0「連結與 SEO」）。

sitemap 包含首頁、選股器、所有個股頁，以及最近 90 天的公告頁。
公告從 raw 重大訊息讀出，每份快照只建一次並快取在記憶體。
"""

from datetime import date, timedelta
from xml.sax.saxutils import escape

from fastapi import APIRouter, Request, Response

from app.core.config import get_settings
from app.market import normalize as nz
from app.market.snapshots import daily_dates, raw_path
from app.market.store import read_json
from app.routers.market import Snapshots

router = APIRouter()

ANNOUNCEMENT_DAYS = 90
ANN_SOURCES = {"twse_ann": nz.parse_twse_announcements, "tpex_ann": nz.parse_tpex_announcements}


def _origin() -> str:
    return get_settings().public_origin[0]


@router.get("/robots.txt", include_in_schema=False)
def robots() -> Response:
    body = "\n".join(
        [
            "User-agent: *",
            "Allow: /",
            "Disallow: /api/",
            "Disallow: /watchlist",
            f"Sitemap: {_origin()}/sitemap.xml",
            "",
        ]
    )
    return Response(body, media_type="text/plain; charset=utf-8")


def _announcement_paths(snapshots, as_of: str) -> list[tuple[str, str]]:
    """最近 90 天的公告：(路徑, 發言日期)。"""
    cutoff = (date.fromisoformat(as_of) - timedelta(days=ANNOUNCEMENT_DAYS)).isoformat()
    seen: dict[str, tuple[str, str]] = {}
    for day in daily_dates(snapshots.store):
        if day < cutoff or day > as_of:
            continue
        for source, parse in ANN_SOURCES.items():
            raw = read_json(snapshots.store, raw_path(source, day))
            for a in parse(raw or []):
                if a["date"] >= cutoff:
                    seen[a["id"]] = (f"/stocks/{a['symbol']}/announcements/{a['id']}", a["date"])
    return sorted(seen.values(), key=lambda x: x[1], reverse=True)


@router.get("/sitemap.xml", include_in_schema=False)
def sitemap(request: Request, snapshots: Snapshots) -> Response:
    snap = snapshots.latest()
    cache = getattr(request.app.state, "sitemap_cache", None)
    if cache and cache[0] == snap.date:
        return Response(cache[1], media_type="application/xml")

    origin = _origin()
    urls: list[tuple[str, str]] = [("/", snap.date), ("/screener", snap.date)]
    urls += [(f"/stocks/{s}", snap.date) for s in sorted(snap.rows)]
    urls += _announcement_paths(snapshots, snap.date)
    body = "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
            *(f"  <url><loc>{escape(origin + path)}</loc><lastmod>{day}</lastmod></url>" for path, day in urls),
            "</urlset>",
            "",
        ]
    )
    request.app.state.sitemap_cache = (snap.date, body)
    return Response(body, media_type="application/xml")
