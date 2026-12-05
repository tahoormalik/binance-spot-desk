"""Reference spot strategy.

The highest supplied timeframe sets the regime. The execution timeframe is the
trigger. New risk is long-only and always carries an ATR stop. This is a
research model, not a claim of profitability.
"""

from __future__ import annotations

from app.backtest.engine import BarContext
from app.domain import Intent
from app.indicators.multi_timeframe import MultiTimeframeAnalysis, analyze


def decide(view: MultiTimeframeAnalysis, has_position: bool, trigger_interval: str) -> Intent | None:
    trigger = view.snapshots.get(trigger_interval)
    if trigger is None:
        return None
    if has_position:
        if view.regime == "bearish":
            return Intent("SELL", reason="Higher-timeframe regime turned bearish.")
        if trigger.close is not None and trigger.ema_fast is not None and trigger.close < trigger.ema_fast:
            return Intent("SELL", reason="Price lost the fast EMA.")
        if trigger.rsi is not None and trigger.rsi >= 75:
            return Intent("SELL", reason="RSI is extended.")
        return None
    if view.regime != "bullish":
        return None
    required = (trigger.close, trigger.rsi, trigger.macd_hist, trigger.ema_fast, trigger.atr)
    if any(value is None for value in required):
        return None
    assert trigger.close is not None
    assert trigger.rsi is not None
    assert trigger.macd_hist is not None
    assert trigger.ema_fast is not None
    assert trigger.atr is not None
    if trigger.rsi <= 50 or trigger.macd_hist <= 0 or trigger.close <= trigger.ema_fast or trigger.atr <= 0:
        return None
    stop = trigger.close - 1.5 * trigger.atr
    if stop <= 0 or stop >= trigger.close:
        return None
    return Intent(
        "BUY",
        stop_price=stop,
        reason="Bullish regime with positive momentum on the trigger timeframe.",
    )


class ReferenceStrategy:
    def on_bar(self, ctx: BarContext) -> Intent | None:
        frames = {ctx.interval: ctx.candles}
        frames.update({interval: candles for interval, candles in ctx.higher.items() if candles})
        view = analyze(frames)
        return decide(view, ctx.position_qty > 0, ctx.interval)
