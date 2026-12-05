"""Performance statistics for a finished backtest.

Ratios are computed from bar-to-bar equity changes and annualised with the
bar interval. They are descriptive. A positive in-sample number is not
evidence that a strategy is profitable.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from app.backtest.engine import BacktestResult, run_backtest
from app.domain import Candle
from app.market.synthetic import INTERVAL_MS

BARS_PER_YEAR = {
    "5m": 365 * 24 * 12,
    "15m": 365 * 24 * 4,
    "1h": 365 * 24,
    "4h": 365 * 6,
    "1d": 365,
}


def summarize(result: BacktestResult, candles: list[Candle], interval: str) -> dict:
    frame = pd.DataFrame(result.equity_curve)
    equity = frame["equity"].astype(float) if not frame.empty else pd.Series(dtype=float)
    returns = equity.pct_change().replace([np.inf, -np.inf], np.nan).dropna()
    periods = BARS_PER_YEAR.get(interval, 365)
    sharpe = _annualised(returns, periods, downside=False)
    sortino = _annualised(returns, periods, downside=True)
    wins = [trade.pnl for trade in result.trades if trade.pnl > 0]
    losses = [trade.pnl for trade in result.trades if trade.pnl <= 0]
    gross_win = float(sum(wins))
    gross_loss = abs(float(sum(losses)))
    rewards = []
    for trade in result.trades:
        risk = abs(trade.entry_price - trade.exit_price)
        if risk:
            rewards.append(abs(trade.pnl) / (risk * trade.quantity) if trade.quantity else 0)
    first = candles[0].close if candles else 0
    last = candles[-1].close if candles else 0
    buy_hold = ((last - first) / first) if first else 0.0
    return {
        "total_return": result.total_return,
        "net_profit": result.ending_equity - result.initial_equity,
        "win_rate": result.win_rate,
        "loss_rate": (1 - result.win_rate) if result.trades else 0.0,
        "max_drawdown": result.max_drawdown,
        "sharpe": sharpe,
        "sortino": sortino,
        "profit_factor": (gross_win / gross_loss) if gross_loss else None,
        "average_win": (gross_win / len(wins)) if wins else 0.0,
        "average_loss": (float(sum(losses)) / len(losses)) if losses else 0.0,
        "average_risk_reward": float(np.mean(rewards)) if rewards else None,
        "trade_count": len(result.trades),
        "fees_paid": result.fees_paid,
        "exposure_time": result.exposure_time,
        "buy_and_hold_return": buy_hold,
        "sample_note": "These figures describe this sample only. They are not a claim of future profit.",
    }


def _annualised(returns: pd.Series, periods: int, downside: bool) -> float | None:
    if len(returns) < 3:
        return None
    if downside:
        sample = returns[returns < 0]
        if len(sample) < 2:
            return None
        deviation = float(sample.std(ddof=1))
    else:
        deviation = float(returns.std(ddof=1))
    if deviation == 0 or math.isnan(deviation):
        return None
    return float(returns.mean() / deviation * math.sqrt(periods))


def walk_forward(
    candles: list[Candle],
    interval: str,
    strategy,
    **kwargs,
) -> dict:
    """Train, validation, and out-of-sample slices. No slice is tuned here."""

    if len(candles) < 90:
        return {"available": False, "reason": "At least 90 bars are required for a three-way split."}
    train_end = int(len(candles) * 0.6)
    valid_end = int(len(candles) * 0.8)
    slices = {
        "train": candles[:train_end],
        "validation": candles[train_end:valid_end],
        "out_of_sample": candles[valid_end:],
    }
    report = {"available": True, "slices": {}}
    for name, subset in slices.items():
        if len(subset) < 30:
            report["slices"][name] = {"available": False, "reason": "Slice is shorter than 30 bars."}
            continue
        result = run_backtest({interval: subset}, interval, strategy, **kwargs)
        report["slices"][name] = {
            "available": True,
            "bars": len(subset),
            "total_return": result.total_return,
            "max_drawdown": result.max_drawdown,
            "trade_count": len(result.trades),
            "ending_equity": result.ending_equity,
        }
    report["conclusion"] = (
        "Out-of-sample results are reported separately. A profitable training slice is not treated as proof."
    )
    return report


def interval_ms(interval: str) -> int:
    if interval not in INTERVAL_MS:
        raise ValueError(f"Unsupported interval {interval}.")
    return INTERVAL_MS[interval]
