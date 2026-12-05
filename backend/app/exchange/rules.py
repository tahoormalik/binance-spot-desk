"""Binance spot symbol filters. Orders that fail them are not sent."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SymbolRules:
    symbol: str
    min_qty: float
    step_size: float
    min_notional: float
    tick_size: float

    def problems(self, quantity: float, price: float) -> list[str]:
        issues = []
        if quantity < self.min_qty:
            issues.append(f"Quantity is below the minimum {self.min_qty}.")
        if self.step_size > 0:
            steps = round(quantity / self.step_size)
            if abs(quantity - steps * self.step_size) > 1e-8:
                issues.append(f"Quantity is not a multiple of the step size {self.step_size}.")
        if price > 0 and quantity * price < self.min_notional:
            issues.append(f"Notional is below the minimum {self.min_notional}.")
        return issues


def parse_symbol_rules(payload: dict) -> SymbolRules:
    symbols = payload.get("symbols") or []
    if not symbols:
        raise ValueError("Exchange info did not include a symbol.")
    info = symbols[0]
    filters = {item["filterType"]: item for item in info.get("filters", [])}
    lot = filters.get("LOT_SIZE", {})
    price = filters.get("PRICE_FILTER", {})
    notional = filters.get("NOTIONAL") or filters.get("MIN_NOTIONAL") or {}
    return SymbolRules(
        symbol=info.get("symbol", ""),
        min_qty=float(lot.get("minQty", 0) or 0),
        step_size=float(lot.get("stepSize", 0) or 0),
        min_notional=float(notional.get("minNotional", 0) or 0),
        tick_size=float(price.get("tickSize", 0) or 0),
    )
