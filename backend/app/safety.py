"""Order-routing guards.

Production hosts are refused unless a caller explicitly opts into the sealed
live path. The execution router never sets that opt-in in this build.
"""

from urllib.parse import urlparse

from app.config import Settings
from app.errors import ApprovalRequired, LiveTradingDisabled

PRODUCTION_HOSTS = frozenset(
    {
        "api.binance.com",
        "api1.binance.com",
        "api2.binance.com",
        "api3.binance.com",
        "api-gcp.binance.com",
    }
)


def assert_live_order_authorized(
    settings: Settings,
    arming_token: str | None,
    approval_status: str | None,
) -> None:
    """Require the env flag, a matching arming token, and an approval.

    Passing this check is necessary and still not sufficient. The router
    refuses to dispatch the order to Binance production.
    """

    if not settings.live_trading_enabled:
        raise LiveTradingDisabled("Live trading is disabled.")
    expected = settings.live_trading_arming_token
    if not expected or arming_token != expected:
        raise LiveTradingDisabled("Live trading is not armed.")
    if approval_status != "approved":
        raise ApprovalRequired("Live orders require an approved trade ticket.")


def assert_host_allows_order(base_url: str, *, allow_live: bool) -> None:
    host = (urlparse(base_url).hostname or "").lower()
    if host in PRODUCTION_HOSTS and not allow_live:
        raise LiveTradingDisabled(
            f"Refusing to send an order to Binance production host {host}."
        )
    if host in PRODUCTION_HOSTS and allow_live:
        raise LiveTradingDisabled(
            "Live order dispatch is sealed in this build. No production order was sent."
        )
