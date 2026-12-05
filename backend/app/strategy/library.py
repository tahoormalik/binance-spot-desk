"""Deterministic spot strategies.

Each strategy reads only completed candles. A signal is a proposal. It does not
place an order, and the AI evaluator cannot change its risk fields.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np

from app.analysis.regime import Regime, classify
from app.domain import Candle
from app.indicators.core import atr, bollinger, ema, last_finite, macd, rsi, sma

STRATEGY_NAMES = (
    "ema_trend",
    "rsi_macd",
    "bollinger_reversion",
    "breakout",
)


@dataclass
class StrategySignal:
    strategy: str
    symbol: str
    action: str
    entry: float | None
    stop_loss: float | None
    take_profit: float | None
    risk_reward: float | None
    confidence: float
    regime: str
    reason: str
    timestamp: int
    indicators: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "strategy": self.strategy,
            "symbol": self.symbol,
            "action": self.action,
            "entry": self.entry,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "risk_reward": self.risk_reward,
            "confidence": self.confidence,
            "regime": self.regime,
            "reason": self.reason,
            "timestamp": self.timestamp,
            "indicators": self.indicators,
        }


def _pack(
    strategy: str,
    symbol: str,
    candles: list[Candle],
    regime: Regime,
    action: str,
    entry: float | None,
    stop: float | None,
    take: float | None,
    confidence: float,
    reason: str,
    indicators: dict,
) -> StrategySignal:
    reward = None
    if entry and stop and take and entry != stop:
        reward = abs(take - entry) / abs(entry - stop)
    return StrategySignal(
        strategy=strategy,
        symbol=symbol,
        action=action,
        entry=entry,
        stop_loss=stop,
        take_profit=take,
        risk_reward=reward,
        confidence=round(confidence, 2),
        regime=regime.trend,
        reason=reason,
        timestamp=candles[-1].close_time if candles else int(datetime.now(timezone.utc).timestamp() * 1000),
        indicators=indicators,
    )


def _flat(strategy: str, symbol: str, candles: list[Candle], regime: Regime, reason: str) -> StrategySignal:
    return _pack(strategy, symbol, candles, regime, "HOLD", None, None, None, 0.0, reason, {})


def _levels(entry: float, atr_value: float, reward_multiple: float = 2.0) -> tuple[float, float]:
    stop = entry - 1.5 * atr_value
    take = entry + 1.5 * atr_value * reward_multiple
    return stop, take


def ema_trend(symbol: str, candles: list[Candle], regime: Regime) -> StrategySignal:
    if len(candles) < 210:
        return _flat("ema_trend", symbol, candles, regime, "EMA 200 is not available yet.")
    if regime.trend not in {"strong_bullish", "weak_bullish"}:
        return _flat("ema_trend", symbol, candles, regime, "Trend strategy stands aside outside a bullish regime.")
    close = np.array([item.close for item in candles], dtype=float)
    volume = np.array([item.volume for item in candles], dtype=float)
    high = np.array([item.high for item in candles], dtype=float)
    low = np.array([item.low for item in candles], dtype=float)
    fast = ema(close, 9)
    slow = ema(close, 21)
    ema50 = last_finite(ema(close, 50))
    ema200 = last_finite(ema(close, 200))
    vol_ma = last_finite(sma(volume, 20))
    atr_value = last_finite(atr(high, low, close, 14))
    if any(value is None for value in (ema50, ema200, vol_ma, atr_value)) or np.isnan(fast[-1]) or np.isnan(slow[-2]):
        return _flat("ema_trend", symbol, candles, regime, "Trend inputs are incomplete.")
    crossed = fast[-2] <= slow[-2] and fast[-1] > slow[-1]
    confirmed = close[-1] > ema50 and ema50 > ema200
    volume_ok = volume[-1] > vol_ma
    if not (crossed and confirmed and volume_ok and atr_value > 0):
        return _flat("ema_trend", symbol, candles, regime, "No EMA 9/21 cross with trend and volume confirmation.")
    stop, take = _levels(float(close[-1]), float(atr_value))
    return _pack(
        "ema_trend",
        symbol,
        candles,
        regime,
        "BUY",
        float(close[-1]),
        stop,
        take,
        0.72 if regime.trend == "strong_bullish" else 0.58,
        "EMA 9 crossed above EMA 21 while price holds above EMA 50 and EMA 200, with volume above its average.",
        {"ema9": float(fast[-1]), "ema21": float(slow[-1]), "ema50": ema50, "ema200": ema200, "atr": atr_value},
    )


def rsi_macd(symbol: str, candles: list[Candle], regime: Regime, higher_bullish: bool) -> StrategySignal:
    if len(candles) < 40:
        return _flat("rsi_macd", symbol, candles, regime, "Not enough bars for RSI and MACD.")
    if not higher_bullish:
        return _flat("rsi_macd", symbol, candles, regime, "Higher timeframe is not bullish, so momentum entries are off.")
    close = np.array([item.close for item in candles], dtype=float)
    volume = np.array([item.volume for item in candles], dtype=float)
    high = np.array([item.high for item in candles], dtype=float)
    low = np.array([item.low for item in candles], dtype=float)
    relative = rsi(close, 14)
    line, signal, hist = macd(close)
    vol_ma = last_finite(sma(volume, 20))
    atr_value = last_finite(atr(high, low, close, 14))
    if np.isnan(relative[-1]) or np.isnan(hist[-1]) or np.isnan(hist[-2]) or atr_value is None or vol_ma is None:
        return _flat("rsi_macd", symbol, candles, regime, "Momentum inputs are incomplete.")
    macd_cross = hist[-2] <= 0 and hist[-1] > 0
    rsi_ok = 50 < relative[-1] < 75
    if not (macd_cross and rsi_ok and volume[-1] > vol_ma):
        return _flat("rsi_macd", symbol, candles, regime, "RSI, MACD and volume do not agree.")
    stop, take = _levels(float(close[-1]), float(atr_value))
    return _pack(
        "rsi_macd",
        symbol,
        candles,
        regime,
        "BUY",
        float(close[-1]),
        stop,
        take,
        0.64,
        "MACD histogram crossed above zero with RSI between 50 and 75 and volume above its average.",
        {"rsi": float(relative[-1]), "macd": float(line[-1]), "macd_signal": float(signal[-1]), "atr": atr_value},
    )


def bollinger_reversion(symbol: str, candles: list[Candle], regime: Regime) -> StrategySignal:
    if regime.trend in {"strong_bullish", "strong_bearish"}:
        return _flat("bollinger_reversion", symbol, candles, regime, "Mean reversion is disabled in a strong trend.")
    if len(candles) < 30:
        return _flat("bollinger_reversion", symbol, candles, regime, "Not enough bars for Bollinger Bands.")
    close = np.array([item.close for item in candles], dtype=float)
    high = np.array([item.high for item in candles], dtype=float)
    low = np.array([item.low for item in candles], dtype=float)
    mid, upper, lower = bollinger(close)
    relative = rsi(close, 14)
    atr_value = last_finite(atr(high, low, close, 14))
    if np.isnan(lower[-1]) or np.isnan(relative[-1]) or atr_value is None:
        return _flat("bollinger_reversion", symbol, candles, regime, "Reversion inputs are incomplete.")
    if not (close[-1] <= lower[-1] and relative[-1] < 35):
        return _flat("bollinger_reversion", symbol, candles, regime, "Price is not at the lower band with a washed-out RSI.")
    entry = float(close[-1])
    stop = entry - float(atr_value)
    take = float(mid[-1])
    if take <= entry:
        return _flat("bollinger_reversion", symbol, candles, regime, "The middle band is not above the entry.")
    return _pack(
        "bollinger_reversion",
        symbol,
        candles,
        regime,
        "BUY",
        entry,
        stop,
        take,
        0.55,
        "Price tagged the lower Bollinger Band with RSI below 35 while the regime is not a strong trend.",
        {"rsi": float(relative[-1]), "bb_lower": float(lower[-1]), "bb_middle": float(mid[-1]), "atr": atr_value},
    )


def breakout(symbol: str, candles: list[Candle], regime: Regime) -> StrategySignal:
    if len(candles) < 30:
        return _flat("breakout", symbol, candles, regime, "Not enough bars to define a range.")
    if regime.volatility == "low" and regime.trend == "sideways":
        return _flat("breakout", symbol, candles, regime, "Breakouts are filtered in a quiet sideways market.")
    close = np.array([item.close for item in candles], dtype=float)
    high = np.array([item.high for item in candles], dtype=float)
    low = np.array([item.low for item in candles], dtype=float)
    volume = np.array([item.volume for item in candles], dtype=float)
    prior_high = float(np.max(high[-21:-1]))
    vol_ma = last_finite(sma(volume, 20))
    atr_value = last_finite(atr(high, low, close, 14))
    span = high[-1] - low[-1]
    close_location = (close[-1] - low[-1]) / span if span else 0
    if vol_ma is None or atr_value is None:
        return _flat("breakout", symbol, candles, regime, "Breakout inputs are incomplete.")
    volume_expansion = volume[-1] > 1.5 * vol_ma
    confirmed = close[-1] > prior_high and close_location >= 0.75 and volume_expansion
    if not confirmed:
        return _flat("breakout", symbol, candles, regime, "No confirmed close through the prior 20-bar high.")
    stop, take = _levels(float(close[-1]), float(atr_value))
    return _pack(
        "breakout",
        symbol,
        candles,
        regime,
        "BUY",
        float(close[-1]),
        stop,
        take,
        0.6,
        "Price closed through the prior 20-bar high in the upper part of the bar, with expanding volume.",
        {"prior_high": prior_high, "close_location": float(close_location), "atr": atr_value},
    )


def evaluate(
    symbol: str,
    candles: list[Candle],
    higher: list[Candle] | None = None,
    enabled: dict[str, bool] | None = None,
) -> list[StrategySignal]:
    flags = {name: True for name in STRATEGY_NAMES}
    if enabled:
        flags.update(enabled)
    regime = classify(candles)
    higher_regime = classify(higher) if higher else regime
    higher_bullish = higher_regime.trend in {"strong_bullish", "weak_bullish"}
    produced = [
        ema_trend(symbol, candles, regime) if flags.get("ema_trend", True) else None,
        rsi_macd(symbol, candles, regime, higher_bullish) if flags.get("rsi_macd", True) else None,
        bollinger_reversion(symbol, candles, regime) if flags.get("bollinger_reversion", True) else None,
        breakout(symbol, candles, regime) if flags.get("breakout", True) else None,
    ]
    return [item for item in produced if item is not None]
