"""`WS /ws/realtime`（SPEC §8.3）。

Client → Server：`{"action":"subscribe"|"unsubscribe","symbol":"2330"}`
Server → Client：status、snapshot、candle、subscription_full，以及每 15 秒一次的 heartbeat。
"""

import re

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.realtime import RealtimeHub

router = APIRouter()

_SYMBOL = re.compile(r"^[0-9A-Z]{4,6}$")


@router.websocket("/ws/realtime")
async def realtime(websocket: WebSocket) -> None:
    hub: RealtimeHub = websocket.app.state.realtime
    await websocket.accept()
    cid, queue = hub.register()

    async def send() -> None:
        while True:
            message = await queue.get()
            if message is None:  # hub 判定這個 client 太慢，斷開
                await websocket.close()
                return
            await websocket.send_json(message)

    try:
        # 用 anyio task group：伺服器關閉或測試取消時，送出端會一起被取消
        async with anyio.create_task_group() as tg:
            tg.start_soon(send)
            await queue.put(hub.status_message())
            try:
                while True:
                    message = await websocket.receive_json()
                    if not isinstance(message, dict):
                        continue
                    action = message.get("action")
                    symbol = str(message.get("symbol") or "").strip().upper()
                    if not _SYMBOL.match(symbol):
                        await queue.put({"type": "status", "state": "error", "message": "股票代碼格式不正確"})
                        continue
                    if action == "subscribe":
                        await hub.subscribe(cid, symbol)
                    elif action == "unsubscribe":
                        await hub.unsubscribe(cid, symbol)
            except (WebSocketDisconnect, RuntimeError, ValueError):
                pass
            finally:
                tg.cancel_scope.cancel()
    finally:
        await hub.unregister(cid)
