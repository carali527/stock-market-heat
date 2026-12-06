from typing import Any

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    try:
        snapshot_date = request.app.state.snapshots.latest_date()
    except Exception:
        snapshot_date = None
    hub = getattr(request.app.state, "realtime", None)
    return {
        "status": "ok",
        "snapshotDate": snapshot_date,
        # 富果連線狀態（SPEC §8.5、§11.1）：disabled / idle / connecting / authenticated / reconnecting / error
        "fugle": hub.state if hub else "disabled",
    }
