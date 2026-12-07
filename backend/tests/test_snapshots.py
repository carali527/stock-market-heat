from app.market.snapshots import daily_path, load_recent_announcements, raw_path
from app.market.store import LocalStore, write_json


def _parse(raw):
    return [{"id": r["id"], "date": r["date"], "time": "09:00:00"} for r in raw]


def test_recent_announcements_drop_items_dated_after_the_snapshot_day(tmp_path):
    # 12/04 的 raw 檔混入 12/06 的公告（舊的寫入問題）：讀取時以公告日期為準，不顯示晚於快照日的公告
    store = LocalStore(tmp_path)
    for day in ("2026-12-02", "2026-12-03", "2026-12-04"):
        write_json(store, daily_path(day), [])
    write_json(store, raw_path("twse_ann", "2026-12-02"), [{"id": "a", "date": "2026-12-02"}])
    write_json(store, raw_path("twse_ann", "2026-12-04"), [{"id": "b", "date": "2026-12-04"}, {"id": "late", "date": "2026-12-06"}])

    items = load_recent_announcements(store, "2026-12-04", {"twse_ann": _parse})

    assert sorted(a["id"] for a in items) == ["a", "b"]
