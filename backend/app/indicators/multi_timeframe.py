"""Multi-timeframe snapshots and the local signal narrative."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.domain import Candle
from app.indicators.core import atr, bollinger, ema, last_finite, macd, rsi, vwap

INTERVAL_MINUTES = {
    "1m": 1,
    "3m": 3,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "2h": 120,
    "4h": 240,
    "1d": 1440,
}


@dataclass
class IndicatorSnapshot:
    interval: str
    close: float | None
    rsi: float | None
    macd: float | None
    macd_signal: float | None
    macd_hist: float | None
    ema_fast: float | None
    ema_slow: float | None
    bb_upper: float | None
    bb_middle: float | None
    bb_lower: float | None
    atr: float | None
    vwap: float | None

    def as_dict(self) -> dict[str, float | str | None]:
        return {
            "interval": self.interval,
            "close": self.close,
            "rsi": self.rsi,
            "macd": self.macd,
            "macd_signal": self.macd_signal,
            "macd_hist": self.macd_hist,
            "ema_fast": self.ema_fast,
            "ema_slow": self.ema_slow,
            "bb_upper": self.bb_upper,
            "bb_middle": self.bb_middle,
            "bb_lower": self.bb_lower,
            "atr": self.atr,
            "vwap": self.vwap,
        }


@dataclass
class MultiTimeframeAnalysis:
    snapshots: dict[str, IndicatorSnapshot]
    regime: str
    bias: str
    primary_interval: str | None
    notes: list[str] = field(default_factory=list)
    narrative: str = ""

    def as_dict(self) -> dict:
        ordered = sorted(self.snapshots, key=lambda item: INTERVAL_MINUTES.get(item, 0))
        return {
            "regime": self.regime,
            "bias": self.bias,
            "primary_interval": self.primary_interval,
            "notes": self.notes,
            "narrative": self.narrative,
            "snapshots": [self.snapshots[key].as_dict() for key in ordered],
        }


def snapshot_from_candles(
    candles: list[Candle],
    interval: str,
    ema_fast: int = 20,
    ema_slow: int = 50,
) -> IndicatorSnapshot:
    if not candles:
        return IndicatorSnapshot(interval, None, None, None, None, None, None, None, None, None, None, None, None)
    closes = np.array([candle.close for candle in candles], dtype=float)
    highs = np.array([candle.high for candle in candles], dtype=float)
    lows = np.array([candle.low for candle in candles], dtype=float)
    volumes = np.array([candle.volume for candle in candles], dtype=float)
    macd_line, macd_signal, macd_hist = macd(closes)
    middle, upper, lower = bollinger(closes)
    return IndicatorSnapshot(
        interval=interval,
        close=float(closes[-1]),
        rsi=last_finite(rsi(closes)),
        macd=last_finite(macd_line),
        macd_signal=last_finite(macd_signal),
        macd_hist=last_finite(macd_hist),
        ema_fast=last_finite(ema(closes, ema_fast)),
        ema_slow=last_finite(ema(closes, ema_slow)),
        bb_upper=last_finite(upper),
        bb_middle=last_finite(middle),
        bb_lower=last_finite(lower),
        atr=last_finite(atr(highs, lows, closes)),
        vwap=last_finite(vwap(highs, lows, closes, volumes)),
    )


def _regime(snapshot: IndicatorSnapshot) -> tuple[str, str]:
    if snapshot.close is None or snapshot.ema_slow is None or snapshot.ema_fast is None:
        return "neutral", f"{snapshot.interval} does not yet have a slow EMA."
    if snapshot.close > snapshot.ema_slow and snapshot.ema_fast > snapshot.ema_slow:
        return "bullish", f"{snapshot.interval} close is above a rising EMA stack."
    if snapshot.close < snapshot.ema_slow and snapshot.ema_fast < snapshot.ema_slow:
        return "bearish", f"{snapshot.interval} close is below a falling EMA stack."
    return "neutral", f"{snapshot.interval} trend is mixed."


def explain(analysis: MultiTimeframeAnalysis) -> str:
    """Deterministic analyst note. This does not call an external model and cannot place orders."""

    if not analysis.snapshots:
        return "No candles are available, so there is no market view."
    sentences = [f"The higher-timeframe regime is {analysis.regime}, and the spot bias is {analysis.bias}."]
    sentences.extend(analysis.notes)
    trigger_key = min(analysis.snapshots, key=lambda item: INTERVAL_MINUTES.get(item, 0))
    trigger = analysis.snapshots[trigger_key]
    details: list[str] = []
    if trigger.rsi is not None:
        details.append(f"RSI({trigger.interval}) is {trigger.rsi:.1f}")
    if trigger.macd_hist is not None:
        direction = "positive" if trigger.macd_hist > 0 else "negative"
        details.append(f"MACD histogram is {direction}")
    if trigger.atr is not None:
        details.append(f"ATR is {trigger.atr:.4f}")
    if trigger.vwap is not None and trigger.close is not None:
        side = "above" if trigger.close >= trigger.vwap else "below"
        details.append(f"price is {side} VWAP")
    if details:
        sentences.append("On the trigger timeframe, " + ", ".join(details) + ".")
    if analysis.bias == "long":
        sentences.append("Spot entries are long-only and still require a stop, risk approval, and an operator approval.")
    else:
        sentences.append("No new long exposure is indicated while the regime is outside a bullish stack.")
    return " ".join(sentences)


def analyze(frames: dict[str, list[Candle]]) -> MultiTimeframeAnalysis:
    snapshots = {
        interval: snapshot_from_candles(candles, interval)
        for interval, candles in frames.items()
        if candles
    }
    if not snapshots:
        empty = MultiTimeframeAnalysis({}, "neutral", "flat", None, ["No candles."])
        empty.narrative = explain(empty)
        return empty
    primary = max(snapshots, key=lambda item: INTERVAL_MINUTES.get(item, 0))
    regime, note = _regime(snapshots[primary])
    bias = "long" if regime == "bullish" else "flat"
    analysis = MultiTimeframeAnalysis(
        snapshots=snapshots,
        regime=regime,
        bias=bias,
        primary_interval=primary,
        notes=[note],
    )
    analysis.narrative = explain(analysis)
    return analysis
