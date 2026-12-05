"""Process wiring."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.guard import install_guards
from app.api.http import install_routes
from app.api.research import router as research_router
from app.config import ROOT, Settings, get_settings
from app.exchange.client import BinanceSpotClient
from app.logging_config import setup_logging
from app.market.engine import MarketDataEngine
from app.services.platform import Platform
from app.storage.db import init_db, make_engine, session_factory

logger = logging.getLogger(__name__)


def build_client(settings: Settings) -> BinanceSpotClient:
    if not settings.binance_use_testnet:
        logger.warning(
            "BINANCE_USE_TESTNET is false. This build keeps the REST client on Binance Spot Testnet."
        )
    return BinanceSpotClient(
        settings.binance_testnet_base_url,
        api_key=settings.binance_api_key,
        api_secret=settings.binance_api_secret,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(
        settings.log_level,
        [
            settings.binance_api_key,
            settings.binance_api_secret,
            settings.live_trading_arming_token,
            settings.operator_token,
            settings.ai_api_key,
        ],
    )
    engine = make_engine(settings.database_url)
    init_db(engine, settings.initial_paper_equity)
    factory = session_factory(engine)
    client = build_client(settings)
    market = MarketDataEngine(client, settings.symbols, settings.intervals, settings.market_poll_seconds)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = None
        if app.state.settings.market_autostart:
            task = asyncio.create_task(app.state.market.run())
        try:
            yield
        finally:
            await app.state.market.stop()
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            app.state.client.close()

    app = FastAPI(
        title="Binance Spot Desk",
        version="0.1.0",
        summary="Paper and Binance Spot Testnet desk. Production orders are sealed.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = settings
    app.state.client = client
    app.state.market = market
    app.state.platform = Platform(settings, factory, market, client)
    install_guards(app)
    install_routes(app)
    app.include_router(research_router)

    dist = ROOT / "frontend" / "dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")
    return app
