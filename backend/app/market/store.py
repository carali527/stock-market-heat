"""快照儲存（SPEC §7.2）：LocalStore（本機）與 GCSStore（正式環境）共用同一介面。

路徑以 `.gz` 結尾時自動 gzip。
"""

import gzip
import json
from pathlib import Path
from typing import Any, Protocol

from app.core.config import Settings, get_settings


class Store(Protocol):
    def read_bytes(self, path: str) -> bytes | None: ...
    def write_bytes(self, path: str, data: bytes) -> None: ...
    def exists(self, path: str) -> bool: ...
    def list(self, prefix: str) -> list[str]: ...


class LocalStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, path: str) -> Path:
        full = (self.root / path).resolve()
        if not full.is_relative_to(self.root.resolve()):
            raise ValueError(f"路徑超出 Store 範圍：{path}")
        return full

    def read_bytes(self, path: str) -> bytes | None:
        full = self._path(path)
        return full.read_bytes() if full.is_file() else None

    def write_bytes(self, path: str, data: bytes) -> None:
        full = self._path(path)
        full.parent.mkdir(parents=True, exist_ok=True)
        tmp = full.with_suffix(full.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(full)

    def exists(self, path: str) -> bool:
        return self._path(path).is_file()

    def list(self, prefix: str) -> list[str]:
        base = self._path(prefix)
        if not base.is_dir():
            return []
        root = self.root.resolve()
        return sorted(str(p.relative_to(root)) for p in base.rglob("*") if p.is_file() and not p.name.endswith(".tmp"))


class GCSStore:
    def __init__(self, bucket: str) -> None:
        from google.cloud import storage  # 延遲載入，本機與測試不需要

        self._bucket = storage.Client().bucket(bucket)

    def read_bytes(self, path: str) -> bytes | None:
        from google.api_core.exceptions import NotFound

        try:
            return self._bucket.blob(path).download_as_bytes()
        except NotFound:
            return None

    def write_bytes(self, path: str, data: bytes) -> None:
        self._bucket.blob(path).upload_from_string(data)

    def exists(self, path: str) -> bool:
        return self._bucket.blob(path).exists()

    def list(self, prefix: str) -> list[str]:
        prefix = prefix.rstrip("/") + "/"
        return sorted(b.name for b in self._bucket.list_blobs(prefix=prefix))


def get_store(settings: Settings | None = None) -> Store:
    settings = settings or get_settings()
    if settings.snapshot_bucket:
        return GCSStore(settings.snapshot_bucket)
    return LocalStore(settings.snapshot_local_dir)


def read_json(store: Store, path: str) -> Any:
    data = store.read_bytes(path)
    if data is None:
        return None
    if path.endswith(".gz"):
        data = gzip.decompress(data)
    return json.loads(data)


def write_json(store: Store, path: str, value: Any) -> None:
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if path.endswith(".gz"):
        data = gzip.compress(data, mtime=0)
    store.write_bytes(path, data)
