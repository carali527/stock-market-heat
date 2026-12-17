import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.core.errors import install_error_handlers
from app.core.logging_json import setup_logging
from app.core.request_id import RequestIdMiddleware
from app.market.store import get_store
from app.routers import ai, health, market, rankings, realtime, screener, seo, spa, stocks
from app.core.config import get_settings
from app.services.ai_guard import AiGuard
from app.services.ai_screener import gemini_generate
from app.services.ai_stock import gemini_stream
from app.services.fugle_rest import CandleService
from app.services.realtime import RealtimeHub
from app.services.snapshots import SnapshotService
from app.services.yahoo import YahooRankings

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # 啟動時載入最新快照；失敗不擋啟動，之後請求時會再試（SPEC §7.1）
    try:
        app.state.snapshots.refresh()
    except Exception:
        log.exception("initial snapshot load failed")
    app.state.realtime.start()
    yield
    await app.state.realtime.stop()


def _has_symbol(app: FastAPI, symbol: str) -> bool:
    # 在 event loop 上呼叫，所以只看記憶體中的快照，不觸發讀檔（SPEC §15.6）
    snap = app.state.snapshots.peek_latest()
    return snap is not None and symbol in snap.rows


def create_app() -> FastAPI:
    setup_logging()
    app = FastAPI(
        title="stock-market-heat", docs_url=None, openapi_url=None, lifespan=lifespan  # 不對外公開 API 清單（SPEC §11.4）
    )
    app.state.snapshots = SnapshotService(get_store())
    app.state.yahoo = YahooRankings()
    settings = get_settings()
    app.state.candles = CandleService(settings.fugle_api_key)
    app.state.ai_guard = AiGuard(
        settings.ai_daily_ip_limit, settings.ai_per_minute_limit, settings.ai_global_daily_limit
    )
    ai_ready = bool(settings.gemini_api_key and settings.gemini_model)
    app.state.ai_stream = gemini_stream(settings) if ai_ready else None
    app.state.ai_generate = gemini_generate(settings) if ai_ready else None
    app.state.realtime = RealtimeHub(
        settings.fugle_api_key,
        max_subscriptions=settings.fugle_max_subscriptions,
        preset=settings.fugle_stream_symbols,
        is_valid_symbol=lambda symbol: _has_symbol(app, symbol),
    )
    app.add_middleware(RequestIdMiddleware)
    install_error_handlers(app)

    app.include_router(health.router)
    app.include_router(market.router)
    app.include_router(stocks.router)
    app.include_router(rankings.router)
    app.include_router(screener.router)
    app.include_router(ai.router)
    app.include_router(seo.router)
    app.include_router(realtime.router)

    assets = spa.STATIC_DIR / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")
    app.include_router(spa.router)  # SPA fallback 必須最後註冊（SPEC §8.5）

    return app


app = create_app()
