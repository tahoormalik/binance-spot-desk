"""Shared market and order types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Side = Literal["BUY", "SELL"]
Action = Literal["BUY", "SELL", "HOLD"]


@dataclass(frozen=True)
class Candle:
    open_time: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    close_time: int

    def as_dict(self) -> dict[str, float | int]:
        return {
            "open_time": self.open_time,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
            "close_time": self.close_time,
        }


@dataclass(frozen=True)
class Intent:
    action: Literal["BUY", "SELL"]
    stop_price: float | None = None
    take_profit: float | None = None
    reason: str = ""


@dataclass
class Position:
    symbol: str
    quantity: float
    avg_price: float


@dataclass
class PaperState:
    cash: float
    day_start_equity: float
    day_key: str
    positions: dict[str, Position] = field(default_factory=dict)
    realized_pnl: float = 0.0

    def equity(self, marks: dict[str, float]) -> float:
        total = self.cash
        for symbol, position in self.positions.items():
            mark = marks.get(symbol, position.avg_price)
            total += position.quantity * mark
        return total


@dataclass(frozen=True)
class Fill:
    symbol: str
    side: Side
    quantity: float
    price: float
    fee: float
    realized_pnl: float
    reason: str = ""
