"""Paper broker. Fills are local and use the same costs and risk rules as the backtest."""

from __future__ import annotations

from datetime import datetime, timezone

from app.backtest.costs import CostModel
from app.domain import Fill, PaperState, Position
from app.errors import InsufficientFunds, RiskLimitBreached, TradingError
from app.risk.manager import RiskManager


class PaperBroker:
    def __init__(self, state: PaperState, cost: CostModel, risk: RiskManager) -> None:
        self.state = state
        self.cost = cost
        self.risk = risk

    def equity(self, marks: dict[str, float]) -> float:
        return self.state.equity(marks)

    def buy(
        self,
        symbol: str,
        price: float,
        now: datetime,
        marks: dict[str, float],
        stop: float | None,
        quantity: float | None = None,
        reason: str = "",
    ) -> Fill:
        symbol = symbol.upper()
        self._roll_day(now, marks)
        equity = self.equity(marks)
        if self.risk.daily_loss_breached(self.state.day_start_equity, equity):
            raise RiskLimitBreached("Daily loss limit is reached. New entries are blocked.")
        if symbol in self.state.positions:
            raise TradingError(f"{symbol} already has an open paper position. Spot entries are not pyramided.")
        fill_price = self.cost.fill_price(price, "BUY")
        if quantity is None:
            if stop is None:
                raise RiskLimitBreached("A stop is required when quantity is left for the risk model to size.")
            sized = self.risk.size_long(equity, self.state.cash, fill_price, stop, self.cost.fee_bps)
        else:
            if stop is None:
                raise RiskLimitBreached("A protective stop below the entry price is required.")
            self.risk.validate_long(equity, fill_price, stop, quantity)
            sized = quantity
        notional = fill_price * sized
        fee = self.cost.fee(notional)
        total = notional + fee
        if total > self.state.cash + 1e-8:
            raise InsufficientFunds("Available cash cannot fund this order.")
        self.state.cash -= total
        self.state.positions[symbol] = Position(symbol=symbol, quantity=sized, avg_price=fill_price)
        return Fill(symbol, "BUY", sized, fill_price, fee, 0.0, reason)

    def sell(
        self,
        symbol: str,
        price: float,
        now: datetime,
        marks: dict[str, float],
        quantity: float | None = None,
        reason: str = "",
    ) -> Fill:
        symbol = symbol.upper()
        self._roll_day(now, marks)
        position = self.state.positions.get(symbol)
        if position is None or position.quantity <= 0:
            raise TradingError(f"No open paper position for {symbol}.")
        sized = position.quantity if quantity is None else quantity
        if sized <= 0 or sized - position.quantity > 1e-8:
            raise TradingError("Sell quantity must be positive and no larger than the open position.")
        fill_price = self.cost.fill_price(price, "SELL")
        notional = fill_price * sized
        fee = self.cost.fee(notional)
        proceeds = notional - fee
        entry_fee_share = self.cost.fee(position.avg_price * sized)
        pnl = (fill_price - position.avg_price) * sized - entry_fee_share - fee
        self.state.cash += proceeds
        self.state.realized_pnl += pnl
        remaining = position.quantity - sized
        if remaining <= 1e-8:
            del self.state.positions[symbol]
        else:
            self.state.positions[symbol] = Position(symbol, remaining, position.avg_price)
        return Fill(symbol, "SELL", sized, fill_price, fee, pnl, reason)

    def _roll_day(self, now: datetime, marks: dict[str, float]) -> None:
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        key = now.astimezone(timezone.utc).date().isoformat()
        if key != self.state.day_key:
            self.state.day_key = key
            self.state.day_start_equity = self.equity(marks)
