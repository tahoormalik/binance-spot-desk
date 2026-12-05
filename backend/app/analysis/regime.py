"""Market regime classification from completed candles.

The labels are descriptive. They are not a forecast and they do not force a trade.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.domain import Candle
from app.indicators.core import adx, atr, bollinger, ema, last_finite


@dataclass(frozen=True)
class Regime:
    trend: str
    volatility: str
    tradable: bool
    adx: float | None
    notes: list[str]

    def as_dict(self) -> dict:
        return {
            "trend": self.trend,
            "volatility": self.volatility,
            "tradable": self.tradable,
            "adx": self.adx,
            "notes": self.notes,
        }


def classify(candles: list[Candle]) -> Regime:
    if len(candles) < 60:
        return Regime("uncertain", "unknown", False, None, ["Not enough completed candles to classify the regime."])
    close = np.array([item.close for item in candles], dtype=float)
    high = np.array([item.high for item in candles], dtype=float)
    low = np.array([item.low for item in candles], dtype=float)
    ema_fast = last_finite(ema(close, 21))
    ema_slow = last_finite(ema(close, 50))
    trend_strength = last_finite(adx(high, low, close, 14))
    band_mid, band_up, band_low = bollinger(close)
    mid = last_finite(band_mid)
    upper = last_finite(band_up)
    lower = last_finite(band_low)
    atr_value = last_finite(atr(high, low, close, 14))
    price = float(close[-1])
    width = ((upper - lower) / mid) if mid and upper is not None and lower is not None and mid else None
    atr_ratio = (atr_value / price) if atr_value else None
    volatility = "high" if (atr_ratio or 0) >= 0.02 or (width or 0) >= 0.08 else "low"
    notes: list[str] = []
    if trend_strength is None or ema_fast is None or ema_slow is None:
        return Regime("uncertain", volatility, False, trend_strength, ["Trend inputs are incomplete."])
    notes.append(f"ADX is {trend_strength:.1f}.")
    if trend_strength >= 25 and price > ema_fast > ema_slow:
        trend = "strong_bullish" if trend_strength >= 35 else "weak_bullish"
    elif trend_strength >= 25 and price < ema_fast < ema_slow:
        trend = "strong_bearish" if trend_strength >= 35 else "weak_bearish"
    else:
        trend = "sideways"
        notes.append("EMA stack and ADX do not agree on a trend.")
    # A strong trend is tradable. Sideways is tradable only for mean reversion.
    # Weak or conflicting states stay flat for trend strategies.
    tradable = trend != "uncertain"
    if volatility == "high":
        notes.append("Volatility is elevated relative to price.")
    return Regime(trend, volatility, tradable, trend_strength, notes)
