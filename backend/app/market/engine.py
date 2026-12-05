"""In-memory market data engine.

Candles are refreshed from Binance Spot over REST. The loop is asynchronous
and keeps the last good book if a poll fails.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime, timezone

from app.domain import Candle
from app.exchange.client import BinanceSpotClient

logger = logging.getLogger(__name__)


class MarketDataEngine:
    def __init__(
        self,
        client: BinanceSpotClient,
        symbols: list[str],
        intervals: list[str],
        poll_seconds: float = 15.0,
    ) -> None:
        self.client = client
        self.symbols = symbols
        self.intervals = intervals
        self.poll_seconds = poll_seconds
        self.last_refresh: datetime | None = None
        self.last_error: str | None = None
        self._candles: dict[tuple[str, str], list[Candle]] = {}
        self._prices: dict[str, float] = {}
        self._lock = threading.Lock()
        self._stop = asyncio.Event()

    def refresh_all(self) -> None:
        updated: dict[tuple[str, str], list[Candle]] = {}
        prices: dict[str, float] = {}
        errors: list[str] = []
        for symbol in self.symbols:
            try:
                prices[symbol] = self.client.ticker_price(symbol)
                for interval in self.intervals:
                    updated[(symbol, interval)] = self.client.klines(symbol, interval, limit=500)
            except Exception as exc:  # network and payload errors stay isolated per symbol
                errors.append(f"{symbol}: {exc}")
                logger.warning("market refresh failed for %s: %s", symbol, exc)
        with self._lock:
            self._candles.update(updated)
            self._prices.update(prices)
            if updated:
                self.last_refresh = datetime.now(timezone.utc)
            self.last_error = "; ".join(errors) if errors else None

    def get(self, symbol: str, interval: str) -> list[Candle]:
        with self._lock:
            return list(self._candles.get((symbol.upper(), interval), []))

    def last_price(self, symbol: str) -> float | None:
        with self._lock:
            return self._prices.get(symbol.upper())

    def snapshot(self) -> dict:
        with self._lock:
            prices = dict(self._prices)
            series = len(self._candles)
        return {
            "prices": prices,
            "series": series,
            "last_refresh": self.last_refresh.isoformat() if self.last_refresh else None,
            "last_error": self.last_error,
        }

    async def run(self) -> None:
        self._stop = asyncio.Event()
        while not self._stop.is_set():
            await asyncio.to_thread(self.refresh_all)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.poll_seconds)
            except TimeoutError:
                continue

    async def stop(self) -> None:
        self._stop.set()
