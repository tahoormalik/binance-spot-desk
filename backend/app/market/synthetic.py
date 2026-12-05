"""Deterministic candle generator for offline research and tests."""

from __future__ import annotations

import numpy as np

from app.domain import Candle

INTERVAL_MS = {
    "1m": 60_000,
    "3m": 180_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "2h": 7_200_000,
    "4h": 14_400_000,
    "1d": 86_400_000,
}


def synthetic_candles(
    count: int = 300,
    seed: int = 7,
    start: float = 100.0,
    drift: float = 0.0004,
    volatility: float = 0.01,
    interval: str = "1h",
    start_time: int = 1_700_000_000_000,
) -> list[Candle]:
    if count < 1:
        raise ValueError("count must be positive.")
    step = INTERVAL_MS[interval]
    rng = np.random.default_rng(seed)
    price = start
    candles: list[Candle] = []
    for index in range(count):
        shock = float(rng.normal())
        close = max(0.01, price * (1 + drift + volatility * shock))
        wick = abs(float(rng.normal())) * 0.002
        high = max(price, close) * (1 + wick)
        low = min(price, close) * (1 - wick)
        volume = float(rng.uniform(10, 100))
        open_time = start_time + index * step
        candles.append(
            Candle(
                open_time=open_time,
                open=price,
                high=high,
                low=low,
                close=close,
                volume=volume,
                close_time=open_time + step - 1,
            )
        )
        price = close
    return candles
