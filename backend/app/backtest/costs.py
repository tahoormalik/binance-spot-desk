"""Transaction cost model used by the backtest and the paper broker."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain import Side


@dataclass(frozen=True)
class CostModel:
    fee_bps: float = 10.0
    slippage_bps: float = 5.0

    def __post_init__(self) -> None:
        if self.fee_bps < 0 or self.slippage_bps < 0:
            raise ValueError("Fees and slippage cannot be negative.")

    def fill_price(self, price: float, side: Side) -> float:
        if price <= 0:
            raise ValueError("Price must be positive.")
        slip = self.slippage_bps / 10_000
        if side == "BUY":
            return price * (1 + slip)
        return price * (1 - slip)

    def fee(self, notional: float) -> float:
        return abs(notional) * self.fee_bps / 10_000
