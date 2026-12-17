from app.market.snapshots import daily_path, load_recent_announcements, raw_path
from app.market.store import LocalStore, write_json
from app.services.snapshots import SnapshotService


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


def test_request_arriving_during_reload_does_not_reload_again():
    """快照過期時，重載期間又有請求進來，只能重載一次（修正前會讀兩次）。"""
    now = [100.0]
    service = SnapshotService(store=None, clock=lambda: now[0])
    service._checked_at = 0.0  # 已過期
    calls = []

    def fake_refresh():
        calls.append(1)
        if len(calls) == 1:
            service._maybe_refresh()  # 模擬另一個請求在這段期間到達

    service.refresh = fake_refresh
    service._maybe_refresh()
    assert len(calls) == 1



def test_missing_announcement_is_found_once_its_raw_file_appears(monkeypatch):
    """查無的公告只快取 60 秒，raw 檔之後寫入，過了快取時間就能找到（修正前：查無會快取到被淘汰）。"""
    from collections import OrderedDict

    from app.services import announcements as ann

    now = [0.0]
    raws: dict[str, list[dict]] = {}
    store = object()
    monkeypatch.setattr(ann, "_clock", lambda: now[0])
    monkeypatch.setattr(ann, "_cache", OrderedDict())
    monkeypatch.setattr(ann, "read_json", lambda _store, path: raws.get(path))
    monkeypatch.setattr(ann, "SOURCES", {"twse_ann": lambda raw: raw})
    aid = "2330-20261216-090000"
    assert ann.find_announcement(store, "2330", aid) is None
    raws[raw_path("twse_ann", "2026-12-16")] = [{"id": aid, "date": "2026-12-16", "time": "09:00:00"}]
    assert ann.find_announcement(store, "2330", aid) is None  # 60 秒內仍是快取的查無
    now[0] = 61
    assert ann.find_announcement(store, "2330", aid)["id"] == aid


def test_index_is_rebuilt_from_snapshot_folder(tmp_path):
    """index.json 由 snapshot/ 資料夾重建，舊的清單不會留下不存在的日期。"""
    from app.market.snapshots import INDEX, publish_snapshot
    from app.market.store import LocalStore, read_json, write_json

    store = LocalStore(tmp_path)
    write_json(store, INDEX, {"dates": ["2026-01-01"]})
    publish_snapshot(store, {"date": "2026-11-30"})
    publish_snapshot(store, {"date": "2026-11-27"}, make_latest=False)
    assert read_json(store, INDEX) == {"dates": ["2026-11-30", "2026-11-27"]}
