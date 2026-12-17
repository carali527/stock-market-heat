"""`WS /ws/realtime`（SPEC §8.3、§15.19）。

Client → Server：`{"action":"subscribe"|"unsubscribe","symbol":"2330"}`
Server → Client：status、snapshot、candle、subscription_full，以及每 15 秒一次的 heartbeat。

握手檢查（ADR 0020）：Origin 必須是本站網域，同一個 IP 的連線數有上限。
被拒絕時先送出統一格式的 error（WebSocket 握手本身不能帶 JSON），再關閉連線。
"""

import re
import time

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.status import WS_1008_POLICY_VIOLATION, WS_1013_TRY_AGAIN_LATER

from app.core.config import get_settings
from app.core.errors import error_payload
from app.services import realtime as rt
from app.services.ai_guard import client_ip
from app.services.realtime import RealtimeHub

router = APIRouter()

_SYMBOL = re.compile(r"^[0-9A-Z]{4,6}$")
# 一條連線每秒最多幾則訊息；正常的前端遠低於這個值。超過就斷線，避免用大量訂閱／取消拖累富果上游
MAX_MESSAGES_PER_SECOND = 10


async def _reject(websocket: WebSocket, close_code: int, code: str, message: str) -> None:
    await websocket.accept()
    await websocket.send_json(error_payload(code, message))
    await websocket.close(code=close_code)


@router.websocket("/ws/realtime")
async def realtime(websocket: WebSocket) -> None:
    origin = (websocket.headers.get("origin") or "").rstrip("/")
    if origin not in get_settings().public_origin:
        await _reject(websocket, WS_1008_POLICY_VIOLATION, "FORBIDDEN_ORIGIN", "不允許從這個網站使用即時行情")
        return

    hub: RealtimeHub = websocket.app.state.realtime
    ip = client_ip(websocket)
    if hub.connections_from(ip) >= rt.MAX_CONNECTIONS_PER_IP:
        await _reject(websocket, WS_1013_TRY_AGAIN_LATER, "RATE_LIMITED", "同一個網路的即時連線數已達上限，請稍後再試")
        return

    await websocket.accept()
    cid, queue = hub.register(ip)

    async def send() -> None:
        while True:
            message = await queue.get()
            if message is None:  # hub 判定這個 client 太慢，斷開
                await websocket.close()
                return
            await websocket.send_json(message)

    flooded = False
    try:
        # 用 anyio task group：伺服器關閉或測試取消時，送出端會一起被取消
        async with anyio.create_task_group() as tg:
            tg.start_soon(send)
            await queue.put(hub.status_message())
            try:
                window_start, count = time.monotonic(), 0
                while True:
                    message = await websocket.receive_json()
                    now = time.monotonic()
                    if now - window_start >= 1:
                        window_start, count = now, 0
                    count += 1
                    if count > MAX_MESSAGES_PER_SECOND:
                        flooded = True
                        break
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
        if flooded:
            await websocket.send_json(error_payload("RATE_LIMITED", "訊息送得太快，連線已中斷"))
            await websocket.close(code=WS_1008_POLICY_VIOLATION)
    finally:
        await hub.unregister(cid)
