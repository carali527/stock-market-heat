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
        clients = {}
        for s in ("1101", "2317", "2330"):  # 每檔一條連線：單一連線最多 2 檔（ADR 0020）
            clock.now += 1
            clients[s], _ = hub.register()
            await hub.subscribe(clients[s], s)
        await ack(hub, up)
        clock.now += 1
        await hub.unsubscribe(clients["2317"], "2317")
        clock.now += 1
        await hub.unsubscribe(clients["1101"], "1101")  # 1101 較早被使用（last_used 較小）

        a, _ = hub.register()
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


def test_per_connection_cap_allows_repeats_and_frees_on_unsubscribe():
    """ADR 0020：同一條連線最多 2 檔；重複訂閱同一檔不佔額外名額。"""

    async def scenario():
        hub, _, _ = make_hub(max_subs=5)
        a, q = hub.register("203.0.113.7")
        await hub.subscribe(a, "2330")
        await hub.subscribe(a, "2317")
        await hub.subscribe(a, "2330")
        assert drain(q) == []
        await hub.subscribe(a, "2454")
        assert drain(q) == [{"type": "subscription_full", "symbol": "2454", "message": rt.CONNECTION_FULL_MESSAGE}]
        assert "2454" not in hub.subs
        await hub.unsubscribe(a, "2317")
        await hub.subscribe(a, "2454")
        assert drain(q) == [] and "2454" in hub.subs

    run(scenario())


def test_per_ip_symbol_cap_counts_every_connection_from_that_ip():
    """ADR 0020：同一個 IP 的所有連線合計最多 2 檔；同一檔共用名額，其他 IP 不受影響。"""

    async def scenario():
        hub, _, _ = make_hub(max_subs=5)
        a, _ = hub.register("203.0.113.7")
        b, qb = hub.register("203.0.113.7")
        c, _ = hub.register("198.51.100.9")
        await hub.subscribe(a, "2330")
        await hub.subscribe(a, "2317")
        await hub.subscribe(b, "2330")
        assert drain(qb) == []
        await hub.subscribe(b, "2454")
        assert drain(qb) == [{"type": "subscription_full", "symbol": "2454", "message": rt.IP_FULL_MESSAGE}]
        await hub.subscribe(c, "2454")
        assert hub.refs["2454"] == {c}

    run(scenario())


def test_connections_per_ip_are_counted_and_released():
    async def scenario():
        hub, _, _ = make_hub()
        a, _ = hub.register("203.0.113.7")
        b, _ = hub.register("203.0.113.7")
        hub.register()  # 沒有 IP 的連線不計入
        await hub.subscribe(a, "2330")
        assert hub.connections_from("203.0.113.7") == 2
        await hub.unregister(a)
        assert hub.connections_from("203.0.113.7") == 1
        assert hub.refs == {}
        await hub.unregister(b)
        assert hub.connections_from("203.0.113.7") == 0 and not hub.ip_clients

    run(scenario())


def test_cancelled_subscribe_is_swept_after_the_delay():
    now = [0.0]
    hub = RealtimeHub("key", max_subscriptions=5, clock=lambda: now[0])
    hub._ensure_running = lambda: None
    hub.state = "authenticated"

    async def cancelled(symbol):
        raise asyncio.CancelledError()  # 模擬送出訂閱時連線被取消

    async def scenario():
        cid, _ = hub.register()
        hub._upstream_subscribe = cancelled
        with pytest.raises(asyncio.CancelledError):
            await hub.subscribe(cid, "2330")
        assert "2330" in hub.subs and hub.refs == {}
        now[0] = rt.UNSUBSCRIBE_DELAY_SECONDS
        await hub.sweep()  # 修正前：沒有 idle_since，永遠不會被清掉

    asyncio.run(scenario())
    assert hub.subs == {}


def test_sweep_survives_symbol_evicted_while_removing():
    """sweep 在等上游送出時，另一個訂閱把後面的代碼淘汰掉，不能因為 KeyError 讓背景清理停止。"""

    class SlowUpstream(FakeUpstream):
        async def send(self, raw):
            await asyncio.sleep(0.05)  # 真的送出時會讓出 event loop
            await super().send(raw)

    async def scenario():
        hub, _, clock = make_hub(max_subs=2)
        hub._upstream = SlowUpstream()
        hub.subs = {
            "A": rt.Subscription(upstream_id="1", idle_since=0.0),
            "B": rt.Subscription(upstream_id="2", idle_since=0.0),
        }
        cid1, _ = hub.register()
        cid2, _ = hub.register()

        async def add_c():
            await asyncio.sleep(0)
            await hub.subscribe(cid1, "C")  # 還有空位，直接加入

        async def add_d():
            await asyncio.sleep(0.01)
            await hub.subscribe(cid2, "D")  # 額度已滿：淘汰閒置的 B

        await asyncio.gather(hub.sweep(), add_c(), add_d())
        assert "A" not in hub.subs and "B" not in hub.subs

    run(scenario())


def test_reconnect_resubscribes_even_if_a_symbol_is_added_while_sending():
    """重連認證後重新訂閱期間，有人加入新代碼，不能因為 dict 大小改變而讓連線崩潰。"""

    class SlowUpstream(FakeUpstream):
        async def send(self, raw):
            await asyncio.sleep(0.05)  # 真的送出時會讓出 event loop
            await super().send(raw)

    async def scenario():
        hub, _, _ = make_hub(max_subs=5)
        hub._upstream = SlowUpstream()
        hub.subs = {"A": rt.Subscription(), "B": rt.Subscription()}
        cid, _ = hub.register()

        async def add_c():
            await asyncio.sleep(0.01)
            await hub.subscribe(cid, "C")

        await asyncio.gather(hub.handle_upstream({"event": "authenticated"}), add_c())
        assert set(hub.subs) == {"A", "B", "C"}

    run(scenario())



def test_concurrent_subscribe_to_same_symbol_while_evicting_sends_one_upstream_subscribe():
    """額度滿時淘汰要 await；等待期間另一個請求訂閱同一檔，不能重複送出訂閱（否則富果多佔一個名額，記不住它）。"""

    class SlowUpstream(FakeUpstream):
        async def send(self, raw):
            await asyncio.sleep(0.05)
            await super().send(raw)

    async def scenario():
        hub, _, _ = make_hub(max_subs=2)
        hub._upstream = SlowUpstream()
        hub.subs = {
            "A": rt.Subscription(upstream_id="1", idle_since=0.0),
            "B": rt.Subscription(upstream_id="2", idle_since=0.0),
        }
        cid1, _ = hub.register()
        cid2, _ = hub.register()
        await asyncio.gather(hub.subscribe(cid1, "C"), hub.subscribe(cid2, "C"))
        assert [m["data"]["symbol"] for m in hub._upstream.events("subscribe")] == ["C"]
        assert set(hub.subs) == {"B", "C"} and hub.refs["C"] == {cid1, cid2}

    run(scenario())
