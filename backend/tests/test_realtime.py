"""富果訂閱預算（SPEC §11.1、§13）：參考計數、延遲取消、LRU、額滿、預先訂閱。"""

import asyncio
import json

import pytest

from app.services import realtime as rt
from app.services.realtime import RealtimeHub


class FakeUpstream:
    def __init__(self):
        self.sent = []

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    def events(self, name):
        return [m for m in self.sent if m["event"] == name]


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def run(coro):
    return asyncio.run(coro)


def make_hub(max_subs=3, preset=(), valid=lambda s: s != "ZZZZ"):
    clock = Clock()
    hub = RealtimeHub("key", max_subscriptions=max_subs, preset=preset, is_valid_symbol=valid, clock=clock)
    hub._ensure_running = lambda: None  # 不啟動背景連線
    up = FakeUpstream()
    hub._upstream = up
    hub.state = "authenticated"
    return hub, up, clock


def drain(queue):
    out = []
    while not queue.empty():
        out.append(queue.get_nowait())
    return out


async def ack(hub, up):
    """模擬富果回覆 subscribed（給每個還沒有 id 的訂閱一個 id）。"""
    for msg in up.events("subscribe"):
        symbol = msg["data"]["symbol"]
        sub = hub.subs.get(symbol)
        if sub and sub.upstream_id is None:
            await hub.handle_upstream({"event": "subscribed", "data": {"id": f"id-{symbol}", "symbol": symbol}})


def test_reference_count_and_delayed_unsubscribe():
    async def scenario():
        hub, up, clock = make_hub()
        a, _ = hub.register()
        b, _ = hub.register()
        await hub.subscribe(a, "2330")
        await hub.subscribe(b, "2330")
        await ack(hub, up)
        assert len(up.events("subscribe")) == 1  # 同一檔只訂一次

        await hub.unsubscribe(a, "2330")
        await hub.unsubscribe(b, "2330")
        clock.now += rt.UNSUBSCRIBE_DELAY_SECONDS - 1
        await hub.sweep()
        assert "2330" in hub.subs and not up.events("unsubscribe")  # 60 秒內不取消

        clock.now += 1
        await hub.sweep()
        assert "2330" not in hub.subs
        assert up.events("unsubscribe") == [{"event": "unsubscribe", "data": {"id": "id-2330"}}]

    run(scenario())


def test_resubscribe_within_delay_keeps_subscription():
    async def scenario():
        hub, up, clock = make_hub()
        a, _ = hub.register()
        await hub.subscribe(a, "2330")
        await hub.unsubscribe(a, "2330")
        clock.now += 30
        await hub.subscribe(a, "2330")
        clock.now += 60
        await hub.sweep()
        assert "2330" in hub.subs and len(up.events("subscribe")) == 1

    run(scenario())


def test_lru_eviction_of_unwatched_symbols():
    async def scenario():
        hub, up, clock = make_hub(max_subs=3)
        a, _ = hub.register()
        for s in ("1101", "2317", "2330"):
            clock.now += 1
            await hub.subscribe(a, s)
        await ack(hub, up)
        clock.now += 1
        await hub.unsubscribe(a, "2317")
        clock.now += 1
        await hub.unsubscribe(a, "1101")  # 1101 較早被使用（last_used 較小）

        await hub.subscribe(a, "2454")
        assert set(hub.subs) == {"2317", "2330", "2454"}
        assert up.events("unsubscribe") == [{"event": "unsubscribe", "data": {"id": "id-1101"}}]

    run(scenario())


def test_full_when_everything_is_watched():
    async def scenario():
        hub, _, _ = make_hub(max_subs=2)
        a, qa = hub.register()
        b, qb = hub.register()
        await hub.subscribe(a, "2330")
        await hub.subscribe(a, "2317")
        await hub.subscribe(b, "2454")
        assert drain(qb) == [
            {"type": "subscription_full", "symbol": "2454", "message": "即時訂閱已滿，已改用非即時資料"}
        ]
        assert "2454" not in hub.subs

    run(scenario())


def test_six_symbols_in_sequence_still_get_realtime():
    """§3.5 驗收：依序打開 6 檔再關閉，第 6 檔仍拿得到即時資料（後端淘汰舊的訂閱）。"""

    async def scenario():
        hub, up, clock = make_hub(max_subs=5)
        a, q = hub.register()
        for s in ("1101", "2317", "2330", "2454", "2303", "2412"):
            clock.now += 1
            await hub.subscribe(a, s)
            await ack(hub, up)
            await hub.unsubscribe(a, s)
        assert "2412" in hub.subs
        assert not [m for m in drain(q) if m.get("type") == "subscription_full"]

    run(scenario())


def test_preset_symbols_count_and_are_never_evicted():
    async def scenario():
        hub, _, clock = make_hub(max_subs=2, preset=("2330",))
        a, q = hub.register()
        await hub.subscribe(a, "2317")
        await hub.unsubscribe(a, "2317")
        await hub.subscribe(a, "2454")  # 淘汰 2317，不能淘汰預先訂閱的 2330
        assert set(hub.subs) == {"2330", "2454"}
        clock.now += 1000
        await hub.sweep()
        assert "2330" in hub.subs

    run(scenario())


def test_invalid_symbol_is_rejected_without_using_budget():
    async def scenario():
        hub, up, _ = make_hub()
        a, q = hub.register()
        await hub.subscribe(a, "ZZZZ")
        assert drain(q)[0]["message"] == "查無此股票"
        assert not up.sent and not hub.subs

    run(scenario())


def test_snapshot_and_candles_are_relayed_with_volume_in_shares():
    async def scenario():
        hub, _, _ = make_hub()
        a, qa = hub.register()
        b, qb = hub.register()
        await hub.subscribe(a, "2330")
        await hub.subscribe(b, "2317")
        row = {"date": "2026-12-01T09:00:00.000+08:00", "open": 1, "high": 2, "low": 1, "close": 2, "volume": 3}
        await hub.handle_upstream(
            {"event": "snapshot", "channel": "candles", "data": {"symbol": "2330", "data": [row]}}
        )
        await hub.handle_upstream({"event": "data", "channel": "candles", "data": {"symbol": "2330", **row, "close": 3}})
        a_msgs = drain(qa)
        assert a_msgs[0] == {"type": "snapshot", "symbol": "2330", "candles": [{**rt.normalize_candle(row)}]}
        assert a_msgs[0]["candles"][0]["volume"] == 3000
        assert a_msgs[1]["type"] == "candle" and a_msgs[1]["candle"]["close"] == 3
        assert drain(qb) == []  # 沒看 2330 的 client 收不到

        # 新的 client 訂閱已經在快取的代碼，立刻拿到 snapshot
        c, qc = hub.register()
        await hub.subscribe(c, "2330")
        assert drain(qc)[0]["candles"][0]["close"] == 3

    run(scenario())


def test_reconnect_resubscribes_everything():
    async def scenario():
        hub, up, _ = make_hub()
        a, q = hub.register()
        await hub.subscribe(a, "2330")
        await hub.subscribe(a, "2317")
        up.sent.clear()
        await hub.handle_upstream({"event": "authenticated", "data": {}})
        assert sorted(m["data"]["symbol"] for m in up.events("subscribe")) == ["2317", "2330"]
        assert {"type": "status", "state": "authenticated"} in drain(q)

    run(scenario())


def test_permanent_auth_error_stops_and_reports():
    async def scenario():
        hub, _, _ = make_hub()
        a, q = hub.register()
        await hub.handle_upstream({"event": "error", "data": {"message": "Invalid authentication credentials"}})
        assert hub.state == "error"
        assert drain(q)[-1]["state"] == "error"
        await hub.subscribe(a, "2330")
        assert drain(q)[-1]["state"] == "error" and not hub.subs

    run(scenario())


def test_upstream_limit_error_reports_full_for_pending_symbol():
    async def scenario():
        hub, up, _ = make_hub(max_subs=5)
        a, q = hub.register()
        await hub.subscribe(a, "2330")
        await ack(hub, up)
        await hub.subscribe(a, "2317")  # 還沒拿到 id
        await hub.handle_upstream({"event": "error", "data": {"message": "Subscription limit exceeded"}})
        assert "2317" not in hub.subs and "2330" in hub.subs
        assert drain(q)[-1] == {"type": "subscription_full", "symbol": "2317", "message": rt.FULL_MESSAGE}

    run(scenario())


def test_unregister_releases_all_symbols():
    async def scenario():
        hub, _, clock = make_hub()
        a, _ = hub.register()
        await hub.subscribe(a, "2330")
        await hub.subscribe(a, "2317")
        await hub.unregister(a)
        assert hub.refs == {}
        assert all(sub.idle_since == clock.now for sub in hub.subs.values())

    run(scenario())


@pytest.mark.parametrize(("attempt", "low", "high"), [(0, 2, 3), (1, 4, 5), (10, 60, 61)])
def test_retry_delay_backoff(attempt, low, high):
    assert low <= rt.retry_delay(attempt) <= high
