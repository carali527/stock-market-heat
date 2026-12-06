"""前端 SPA：提供 build 出來的靜態檔，其餘路徑回傳 index.html（SPEC §8.5）。必須最後註冊。"""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.core.errors import ApiError

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"
_RESERVED_PREFIXES = ("api/", "ws/", "assets/", "health")

router = APIRouter()


@router.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str) -> FileResponse:
    if full_path.startswith(_RESERVED_PREFIXES):
        raise ApiError(404, "NOT_FOUND", "找不到資源")

    root = STATIC_DIR.resolve()
    if full_path:
        candidate = (root / full_path).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            return FileResponse(candidate)

    index = root / "index.html"
    if not index.is_file():
        raise ApiError(404, "NOT_FOUND", "前端尚未建置")
    return FileResponse(index)
