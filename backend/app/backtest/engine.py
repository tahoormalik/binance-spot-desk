"""Event-driven spot backtest.

Signals are computed on a closed bar and filled on the next bar's open.
The stop is live on the fill bar: a gap through it exits at the open, and a
wick through it exits at the stop. Fees and adverse slippage apply to every
fill. Exposure is long-only. The daily loss limit blocks new entries and still
allows exits.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol

from app.backtest.costs import CostModel
from app.domain import Candle, Intent
from app.errors import RiskLimitBreached
from app.risk.manager import RiskManager


@dataclass
class BarContext:
    index: int
    interval: str
    candles: list[Candle]
    higher: dict[str, list[Candle]]
    position_qty: float
    equity: float
    cash: float


class Strategy(Protocol):
    def on_bar(self, ctx: BarContext) -> Intent | None: ...


@dataclass
class ClosedTrade:
    entry_time: int
    exit_time: int
    entry_price: float
    exit_price: float
    quantity: float
    fees: float
    pnl: float
    reason: str

    def as_dict(self) -> dict:
        return {
            "entry_time": self.entry_time,
            "exit_time": self.exit_time,
            "entry_price": self.entry_price,
            "exit_price": self.exit_price,
            "quantity": self.quantity,
            "fees": self.fees,
            "pnl": self.pnl,
            "reason": self.reason,
        }


@dataclass
class BacktestResult:
    initial_equity: float
    ending_equity: float
    trades: list[ClosedTrade] = field(default_factory=list)
    equity_curve: list[dict[str, float | int]] = field(default_factory=list)
    fees_paid: float = 0.0
    entries_blocked: int = 0
    max_drawdown: float = 0.0
    exposure_time: float = 0.0

    @property
    def total_return(self) -> float:
        if self.initial_equity == 0:
            return 0.0
        return (self.ending_equity - self.initial_equity) / self.initial_equity

    @property
    def win_rate(self) -> float:
        if not self.trades:
            return 0.0
        wins = sum(1 for trade in self.trades if trade.pnl > 0)
        return wins / len(self.trades)

    def as_dict(self) -> dict:
        return {
            "initial_equity": self.initial_equity,
            "ending_equity": self.ending_equity,
            "total_return": self.total_return,
            "max_drawdown": self.max_drawdown,
            "win_rate": self.win_rate,
            "trade_count": len(self.trades),
            "fees_paid": self.fees_paid,
            "entries_blocked": self.entries_blocked,
            "exposure_time": self.exposure_time,
            "trades": [trade.as_dict() for trade in self.trades],
            "equity_curve": _downsample(self.equity_curve, 300),
        }


def candles_asof(candles: list[Candle], as_of_close_time: int) -> list[Candle]:
    """Candles whose close is known at ``as_of_close_time`` (no lookahead)."""

    return [candle for candle in candles if candle.close_time <= as_of_close_time]


def _day(open_time_ms: int):
    return datetime.fromtimestamp(open_time_ms / 1000, tz=timezone.utc).date()


def _downsample(points: list[dict], limit: int) -> list[dict]:
    if len(points) <= limit:
        return points
    step = len(points) / limit
    return [points[int(index * step)] for index in range(limit)]


def _max_drawdown(equities: list[float]) -> float:
    peak = equities[0] if equities else 0.0
    worst = 0.0
    for equity in equities:
        peak = max(peak, equity)
        if peak > 0:
            worst = max(worst, (peak - equity) / peak)
    return worst


def run_backtest(
    candles_by_interval: dict[str, list[Candle]],
    execution_interval: str,
    strategy: Strategy,
    initial_equity: float = 10_000.0,
    fee_bps: float = 10.0,
    slippage_bps: float = 5.0,
    risk_per_trade: float = 0.01,
    daily_loss_limit: float = 0.02,
) -> BacktestResult:
    execution = candles_by_interval.get(execution_interval) or []
    if len(execution) < 3:
        raise ValueError("At least 3 candles are required.")
    cost = CostModel(fee_bps=fee_bps, slippage_bps=slippage_bps)
    risk = RiskManager(max_risk_per_trade=risk_per_trade, max_daily_loss=daily_loss_limit)

    cash = initial_equity
    quantity = 0.0
    entry_price = 0.0
    entry_fee = 0.0
    entry_time = 0
    stop: float | None = None
    target: float | None = None
    pending: Intent | None = None
    bars_in_position = 0
    closed: list[ClosedTrade] = []
    curve: list[dict[str, float | int]] = []
    fees_paid = 0.0
    entries_blocked = 0
    day_key = None
    day_start = initial_equity

    def mark(price: float) -> float:
        return cash + quantity * price

    def close_position(raw_price: float, when: int, reason: str) -> None:
        nonlocal cash, quantity, entry_price, entry_fee, stop, target, fees_paid, bars_in_position
        fill = cost.fill_price(raw_price, "SELL")
        notional = fill * quantity
        fee = cost.fee(notional)
        cash += notional - fee
        fees_paid += fee
        pnl = (fill - entry_price) * quantity - entry_fee - fee
        closed.append(
            ClosedTrade(
                entry_time=entry_time,
                exit_time=when,
                entry_price=entry_price,
                exit_price=fill,
                quantity=quantity,
                fees=entry_fee + fee,
                pnl=pnl,
                reason=reason,
            )
        )
        quantity = 0.0
        entry_price = 0.0
        entry_fee = 0.0
        stop = None
        target = None

    for index in range(1, len(execution)):
        bar = execution[index]
        equity_open = mark(bar.open)
        current_day = _day(bar.open_time)
        if current_day != day_key:
            day_key = current_day
            day_start = equity_open
        halted = risk.daily_loss_breached(day_start, equity_open)

        if pending is not None and pending.action == "SELL" and quantity > 0:
            close_position(bar.open, bar.open_time, pending.reason or "Exit signal.")
        elif pending is not None and pending.action == "BUY" and quantity == 0:
            if halted:
                entries_blocked += 1
            elif pending.stop_price is None or bar.open <= pending.stop_price:
                entries_blocked += 1
            else:
                fill = cost.fill_price(bar.open, "BUY")
                try:
                    sized = risk.size_long(equity_open, cash, fill, pending.stop_price, fee_bps)
                    notional = fill * sized
                    fee = cost.fee(notional)
                    cash -= notional + fee
                    fees_paid += fee
                    quantity = sized
                    entry_price = fill
                    entry_fee = fee
                    entry_time = bar.open_time
                    stop = pending.stop_price
                    target = pending.take_profit
                except RiskLimitBreached:
                    entries_blocked += 1
        pending = None

        if quantity > 0:
            bars_in_position += 1
        # When a bar trades through both the stop and the target, the stop is used.
        if quantity > 0 and stop is not None and bar.low <= stop:
            raw = bar.open if bar.open <= stop else stop
            close_position(raw, bar.open_time, "Stop loss.")
        elif quantity > 0 and target is not None and bar.high >= target:
            raw = bar.open if bar.open >= target else target
            close_position(raw, bar.open_time, "Take profit.")

        equity_close = mark(bar.close)
        curve.append({"time": bar.close_time, "equity": equity_close})

        higher = {
            interval: candles_asof(series, bar.close_time)
            for interval, series in candles_by_interval.items()
            if interval != execution_interval
        }
        ctx = BarContext(
            index=index,
            interval=execution_interval,
            candles=execution[: index + 1],
            higher=higher,
            position_qty=quantity,
            equity=equity_close,
            cash=cash,
        )
        pending = strategy.on_bar(ctx)

    ending = mark(execution[-1].close)
    equities = [float(point["equity"]) for point in curve]
    return BacktestResult(
        initial_equity=initial_equity,
        ending_equity=ending,
        trades=closed,
        equity_curve=curve,
        fees_paid=fees_paid,
        entries_blocked=entries_blocked,
        max_drawdown=_max_drawdown(equities),
        exposure_time=(bars_in_position / len(curve)) if curve else 0.0,
    )


class ScheduledStrategy:
    """Test double. Keys are the closed-bar indexes that emit an intent."""

    def __init__(self, intents: dict[int, Intent]) -> None:
        self.intents = intents

    def on_bar(self, ctx: BarContext) -> Intent | None:
        return self.intents.get(ctx.index)
