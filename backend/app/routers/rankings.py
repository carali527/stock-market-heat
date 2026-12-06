"""盤中熱門排行（SPEC §8.1 `GET /api/rankings/yahoo`）。"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request

router = APIRouter(prefix="/api/rankings")


@router.get("/yahoo")
def yahoo(request: Request, type: Annotated[Literal["volume", "change-up"], Query()] = "volume") -> dict[str, Any]:
    return request.app.state.yahoo.get(type)
