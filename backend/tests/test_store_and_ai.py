import json

import pytest

from app.market import ai_daily
from app.market.presets import load_presets, matched_presets
from app.market.sources import cnyes
from app.market.store import LocalStore, read_json, write_json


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


def test_cnyes_to_news_dedups_and_sorts():
    items = [
        {"newsId": 1, "title": " a ", "publishAt": 10, "stock": ["2330", ""]},
        {"newsId": 2, "title": "b", "publishAt": 20, "stock": None},
        {"newsId": 1, "title": "dup", "publishAt": 10, "stock": []},
    ]
    assert cnyes.to_news(items) == [
        {"newsId": 2, "title": "b", "publishAt": 20, "stocks": []},
        {"newsId": 1, "title": "a", "publishAt": 10, "stocks": ["2330"]},
    ]


def test_presets_from_config():
    assert [p["id"] for p in load_presets()] == [
        "volume_surge_red", "break_ma60", "new_high_52w", "rsi_oversold", "high_yield", "revenue_growth", "news_heating",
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


def test_generate_market_daily_failures_do_not_raise():
    snap = {"date": "2026-11-30"}
    assert ai_daily.generate_market_daily(snap, None)["status"] == "failed"

    def boom(_s, _u):
        raise TimeoutError

    assert ai_daily.generate_market_daily(snap, boom)["status"] == "failed"
