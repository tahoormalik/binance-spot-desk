"""Position sizing and loss limits for spot (long-only) exposure."""

from __future__ import annotations

import math

from app.errors import RiskLimitBreached


def floor8(value: float) -> float:
    return math.floor(value * 100_000_000) / 100_000_000


class RiskManager:
    def __init__(
        self,
        max_risk_per_trade: float = 0.01,
        max_daily_loss: float = 0.02,
        max_positions: int = 3,
        max_exposure: float = 1.0,
        max_consecutive_losses: int = 4,
    ) -> None:
        if not 0 < max_risk_per_trade <= 1:
            raise ValueError("max_risk_per_trade must be between 0 and 1.")
        if not 0 < max_daily_loss <= 1:
            raise ValueError("max_daily_loss must be between 0 and 1.")
        self.max_risk_per_trade = max_risk_per_trade
        self.max_daily_loss = max_daily_loss
        self.max_positions = max_positions
        self.max_exposure = max_exposure
        self.max_consecutive_losses = max_consecutive_losses

    def check_new_entry(
        self,
        *,
        open_symbols: list[str],
        symbol: str,
        equity: float,
        invested: float,
        new_notional: float,
        consecutive_losses: int,
    ) -> None:
        if symbol not in open_symbols and len(open_symbols) >= self.max_positions:
            raise RiskLimitBreached(f"The book already holds the maximum of {self.max_positions} positions.")
        if consecutive_losses >= self.max_consecutive_losses:
            raise RiskLimitBreached("Maximum consecutive losses reached. New entries are suspended.")
        if equity <= 0:
            raise RiskLimitBreached("Equity must be positive.")
        exposure = (invested + new_notional) / equity
        if exposure - self.max_exposure > 1e-8:
            raise RiskLimitBreached(
                f"This order would take portfolio exposure to {exposure:.1%}, above the {self.max_exposure:.1%} limit."
            )

    def daily_loss_breached(self, day_start_equity: float, equity: float) -> bool:
        if day_start_equity <= 0:
            return True
        return (equity - day_start_equity) / day_start_equity <= -self.max_daily_loss

    def size_long(
        self,
        equity: float,
        cash: float,
        entry: float,
        stop: float,
        fee_bps: float,
    ) -> float:
        if entry <= 0 or stop <= 0 or stop >= entry:
            raise RiskLimitBreached("A protective stop below the entry price is required.")
        if equity <= 0 or cash <= 0:
            raise RiskLimitBreached("Equity and cash must be positive to open a position.")
        risk_cash = equity * self.max_risk_per_trade
        quantity = risk_cash / (entry - stop)
        fee_rate = fee_bps / 10_000
        affordable = cash / (entry * (1 + fee_rate))
        quantity = floor8(min(quantity, affordable))
        if quantity <= 0:
            raise RiskLimitBreached("Available cash cannot fund a position inside the risk limit.")
        self.validate_long(equity, entry, stop, quantity)
        return quantity

    def validate_long(self, equity: float, entry: float, stop: float, quantity: float) -> None:
        if quantity <= 0:
            raise RiskLimitBreached("Quantity must be positive.")
        if stop is None or stop >= entry:
            raise RiskLimitBreached("A protective stop below the entry price is required.")
        risk = quantity * (entry - stop)
        allowed = equity * self.max_risk_per_trade
        # Flooring quantity can leave a remainder of less than one price tick of risk.
        if risk - allowed > 1e-6:
            raise RiskLimitBreached(
                f"Trade risk {risk:.4f} exceeds the {self.max_risk_per_trade:.2%} equity limit ({allowed:.4f})."
            )
