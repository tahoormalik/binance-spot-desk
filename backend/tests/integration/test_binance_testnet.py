"""Public Binance Spot Testnet checks. No orders are sent."""

import pytest

from app.exchange.client import BinanceSpotClient

pytestmark = pytest.mark.integration


def test_spot_testnet_public_market_data():
    client = BinanceSpotClient("https://testnet.binance.vision", timeout=20.0)
    try:
        assert client.ping() is True
        assert client.server_time() > 1_500_000_000_000
        price = client.ticker_price("BTCUSDT")
        candles = client.klines("BTCUSDT", "1h", limit=5)
    finally:
        client.close()
    assert price > 0
    assert len(candles) >= 1
    last = candles[-1]
    assert last.high >= last.low
    assert last.high >= last.open
    assert last.high >= last.close
    assert last.low <= last.open
    assert last.low <= last.close
