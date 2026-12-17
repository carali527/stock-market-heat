import json
from pathlib import Path

import pytest

from app.market import ai_daily
from app.market.presets import load_presets
from app.services.screener import matched_presets
from app.market.sources import yahoo_rss
from app.market.store import LocalStore, read_json, write_json

FIXTURES = Path(__file__).parent / "fixtures"


def test_local_store_roundtrip_gzip(tmp_path):
    store = LocalStore(tmp_path)
    write_json(store, "daily/2026-11-30.json.gz", [{"a": "台積電"}])
    write_json(store, "snapshot/latest.json", {"date": "2026-11-30"})
    assert read_json(store, "daily/2026-11-30.json.gz") == [{"a": "台積電"}]
    assert (tmp_path / "daily/2026-11-30.json.gz").read_bytes()[:2] == b"\x1f\x8b"
    assert store.list("daily") == ["daily/2026-11-30.json.gz"]
    assert read_json(store, "missing.json") is None


def test_local_store_blocks_traversal(tmp_path):
    with pytest.raises(ValueError):
        LocalStore(tmp_path / "root").write_bytes("../escape.json", b"x")


def test_yahoo_rss_parse_dedups_sorts_and_keeps_only_title_and_link():
    xml_text = (FIXTURES / "yahoo" / "tw-market.xml").read_text(encoding="utf-8")
    items = yahoo_rss.parse(xml_text)
    assert [i["title"] for i in items] == ["測試新聞標題 A", "測試新聞標題 B"]
    assert set(items[0]) == {"newsId", "title", "url", "publishAt"}  # 不保存 description
    assert items[0]["url"] == "https://tw.news.yahoo.com/test-a.html"
    assert items[0]["newsId"] == yahoo_rss.news_id(items[0]["url"])


def test_presets_from_config():
    assert [p["id"] for p in load_presets()] == [
        "volume_surge_red", "break_ma60", "new_high_52w", "rsi_oversold", "high_yield", "revenue_growth",
    ]
    row = {"volume_ratio_5d": 2.5, "change_pct": 4.0, "rsi14": None, "dividend_yield": 6, "pe": -1}
    assert matched_presets(row) == ["volume_surge_red"]


def _sections(**override):
    sections = [{"title": t, "text": f"{t}內容"} for t in ai_daily.SECTION_TITLES]
    sections[0].update(override)
    return json.dumps({"sections": sections}, ensure_ascii=False)


def test_parse_sections_ok_and_code_fence():
    assert len(ai_daily.parse_sections(_sections())) == 4
    assert len(ai_daily.parse_sections("```json\n" + _sections() + "\n```")) == 4


@pytest.mark.parametrize("bad", [_sections(text="建議逢低買進台積電"), _sections(title="總結"), "not json"])
def test_parse_sections_rejects(bad):
    with pytest.raises(Exception):
        ai_daily.parse_sections(bad)


@pytest.mark.parametrize(
    "text",
    ["外資資金進場，成交值放大", "產業布局轉向半導體", "前五大的加碼與減碼跡象不明顯", "可以看到資金進場的跡象", "投資人反應買進意願升溫"],
)
def test_neutral_market_wording_is_allowed(text):
    assert len(ai_daily.parse_sections(_sections(text=text))) == 4


@pytest.mark.parametrize("text", ["建議布局半導體", "可以進場觀察", "適合分批買進", "目標價 2000 元", "逢低布局"])
def test_advisory_wording_is_rejected(text):
    with pytest.raises(ValueError, match="禁止用語"):
        ai_daily.parse_sections(_sections(text=text))


def test_generate_market_daily_failures_do_not_raise():
    snap = {"date": "2026-11-30"}
    assert ai_daily.generate_market_daily(snap, None)["status"] == "failed"

    def boom(_s, _u):
        raise TimeoutError

    assert ai_daily.generate_market_daily(snap, boom)["status"] == "failed"


def test_load_recent_news_skips_legacy_cnyes_items(tmp_path):
    from app.market.snapshots import load_recent_news, news_path

    store = LocalStore(tmp_path)
    write_json(store, news_path("2026-11-29"), [{"newsId": 1, "title": "舊", "publishAt": 1, "stocks": ["2330"]}])
    write_json(
        store,
        news_path("2026-11-30"),
        [{"newsId": "abc", "title": "新", "url": "https://tw.news.yahoo.com/x.html", "publishAt": 2, "source": "Yahoo股市"}],
    )
    assert [n["title"] for n in load_recent_news(store, "2026-11-30")] == ["新"]


def test_rss_keeps_only_https_links():
    xml = (
        "<rss><channel>"
        "<item><title>好</title><link>https://tw.stock.yahoo.com/a</link><pubDate>Mon, 30 Nov 2026 01:00:00 +0800</pubDate></item>"
        "<item><title>壞</title><link>javascript:alert(1)</link><pubDate>Mon, 30 Nov 2026 01:00:00 +0800</pubDate></item>"
        "</channel></rss>"
    )
    assert [n["title"] for n in yahoo_rss.parse(xml)] == ["好"]

