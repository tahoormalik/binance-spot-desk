"""The only order router.

Paper fills stay local. Testnet orders require credentials and an approval.
Live orders are rejected after the authorization checks and are never sent.
"""

from __future__ import annotations

from app.config import Settings
from app.errors import ApprovalRequired, LiveTradingDisabled, TradingError
from app.exchange.client import BinanceSpotClient
from app.safety import assert_live_order_authorized


class ExecutionRouter:
    def __init__(self, settings: Settings, client: BinanceSpotClient) -> None:
        self.settings = settings
        self.client = client

    def route_exchange_order(
        self,
        *,
        mode: str,
        symbol: str,
        side: str,
        quantity: float,
        approval_status: str,
        arming_token: str | None = None,
    ) -> dict:
        if approval_status != "approved":
            raise ApprovalRequired("An approved trade ticket is required before an order can be sent.")
        if mode == "paper":
            raise TradingError("Paper orders are filled by the paper broker.")
        if mode == "live":
            assert_live_order_authorized(self.settings, arming_token, approval_status)
            raise LiveTradingDisabled(
                "Live order dispatch is sealed in this build. No production order was sent."
            )
        if mode != "testnet":
            raise TradingError(f"Unknown execution mode {mode}.")
        if not self.settings.binance_use_testnet:
            raise LiveTradingDisabled("Testnet routing is unavailable while the client is pointed at mainnet.")
        return self.client.place_order(symbol=symbol, side=side, quantity=quantity, allow_live=False)
