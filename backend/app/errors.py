"""Domain errors. API handlers map these to HTTP responses."""


class TradingError(Exception):
    """Base class for expected trading failures."""


class LiveTradingDisabled(TradingError):
    """Production orders are refused."""


class KillSwitchEngaged(TradingError):
    """Emergency shutdown is active."""


class RiskLimitBreached(TradingError):
    """A per-trade or daily risk limit blocked the order."""


class ApprovalRequired(TradingError):
    """The order has not been approved."""


class InsufficientFunds(TradingError):
    """Cash cannot fund the order."""


class NotFoundError(TradingError):
    """The requested record does not exist."""


class BinanceError(TradingError):
    """Binance returned an error or an unexpected payload."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
