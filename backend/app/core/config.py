"""環境變數設定（SPEC §11.5）。每次呼叫重新讀取，方便測試用 monkeypatch 切換。"""

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    fugle_api_key: str
    gemini_api_key: str
    gemini_model: str
    snapshot_bucket: str
    snapshot_local_dir: Path
    attention_weights: tuple[float, float, float]
    fugle_max_subscriptions: int = 5
    fugle_stream_symbols: tuple[str, ...] = ()
    public_origin: tuple[str, ...] = ()
    ai_daily_ip_limit: int = 10
    ai_per_minute_limit: int = 5
    ai_global_daily_limit: int = 200


def _weights(raw: str) -> tuple[float, float, float]:
    parts = [float(p) for p in raw.split(",")]
    if len(parts) != 3:
        raise ValueError("ATTENTION_WEIGHTS 必須是三個數字，例如 0.4,0.4,0.2")
    return parts[0], parts[1], parts[2]


def get_settings() -> Settings:
    local_dir = Path(os.getenv("SNAPSHOT_LOCAL_DIR") or ".data")
    if not local_dir.is_absolute():
        local_dir = BACKEND_DIR / local_dir
    return Settings(
        fugle_api_key=os.getenv("FUGLE_API_KEY", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "").strip(),
        snapshot_bucket=os.getenv("SNAPSHOT_BUCKET", "").strip(),
        snapshot_local_dir=local_dir,
        attention_weights=_weights(os.getenv("ATTENTION_WEIGHTS") or "0.4,0.4,0.2"),
        fugle_max_subscriptions=int(os.getenv("FUGLE_MAX_SUBSCRIPTIONS") or 5),
        fugle_stream_symbols=tuple(
            s.strip().upper() for s in (os.getenv("FUGLE_STREAM_SYMBOLS") or "").split(",") if s.strip()
        ),
        # 沒設定時只接受本機開發的前端（Vite 5173）
        public_origin=tuple(
            o.strip().rstrip("/")
            for o in (os.getenv("PUBLIC_ORIGIN") or "http://localhost:5173,http://127.0.0.1:5173").split(",")
            if o.strip()
        ),
        ai_daily_ip_limit=int(os.getenv("AI_DAILY_IP_LIMIT") or 10),
        ai_per_minute_limit=int(os.getenv("AI_PER_MINUTE_LIMIT") or 5),
        ai_global_daily_limit=int(os.getenv("AI_GLOBAL_DAILY_LIMIT") or 200),
    )
