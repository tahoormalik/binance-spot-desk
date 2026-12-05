import hashlib
import hmac
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.config import Settings
from app.errors import ApprovalRequired, LiveTradingDisabled
from app.exchange.client import BinanceSpotClient
from app.exchange.ws import parse_kline_message
from app.execution.router import ExecutionRouter
from app.logging_config import redact
from app.market.engine import MarketDataEngine
from app.market.synthetic import synthetic_candles
from app.safety import assert_host_allows_order, assert_live_order_authorized
from app.services.platform import resample


def test_live_authorization_requires_flag_token_and_approval():
    disabled = Settings(_env_file=None, live_trading_enabled=False, live_trading_arming_token="arm")
    with pytest.raises(LiveTradingDisabled):
        assert_live_order_authorized(disabled, "arm", "approved")

    armed = Settings(_env_file=None, live_trading_enabled=True, live_trading_arming_token="arm")
    with pytest.raises(LiveTradingDisabled):
        assert_live_order_authorized(armed, "wrong", "approved")
    with pytest.raises(ApprovalRequired):
        assert_live_order_authorized(armed, "arm", "pending")
    assert_live_order_authorized(armed, "arm", "approved")


def test_production_host_never_receives_an_order():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={})

    http = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.binance.com")
    client = BinanceSpotClient("https://api.binance.com", "key", "secret", http=http)
    with pytest.raises(LiveTradingDisabled):
        client.place_order(symbol="BTCUSDT", side="BUY", quantity=1, allow_live=False)
    with pytest.raises(LiveTradingDisabled, match="sealed"):
        client.place_order(symbol="BTCUSDT", side="BUY", quantity=1, allow_live=True)
    assert calls == []
    assert_host_allows_order("https://testnet.binance.vision", allow_live=False)


def test_router_seals_live_dispatch_even_when_authorized():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"orderId": 1})

    http = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://testnet.binance.vision")
    client = BinanceSpotClient("https://testnet.binance.vision", "key", "secret", http=http)
    settings = Settings(
        _env_file=None,
        live_trading_enabled=True,
        live_trading_arming_token="arm-token",
        binance_use_testnet=True,
    )
    router = ExecutionRouter(settings, client)
    with pytest.raises(LiveTradingDisabled, match="sealed"):
        router.route_exchange_order(
            mode="live",
            symbol="BTCUSDT",
            side="BUY",
            quantity=0.01,
            approval_status="approved",
            arming_token="arm-token",
        )
    assert calls == []


def test_signed_testnet_request_uses_hmac_and_does_not_log_the_secret(caplog):
    def handler(request: httpx.Request) -> httpx.Response:
        query = parse_qs(urlparse(str(request.url)).query)
        payload = {key: value[0] for key, value in query.items() if key != "signature"}
        # Recreate the signed query in insertion order used by the client.
        serialized = (
            f"symbol={payload['symbol']}&side={payload['side']}&type={payload['type']}"
            f"&quantity={payload['quantity']}&timestamp={payload['timestamp']}&recvWindow={payload['recvWindow']}"
        )
        expected = hmac.new(b"top-secret", serialized.encode(), hashlib.sha256).hexdigest()
        assert query["signature"][0] == expected
        assert request.headers["X-MBX-APIKEY"] == "key-id"
        return httpx.Response(200, json={"orderId": 7, "status": "FILLED", "executedQty": "0.01"})

    http = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://testnet.binance.vision")
    client = BinanceSpotClient(
        "https://testnet.binance.vision",
        "key-id",
        "top-secret",
        http=http,
        clock=lambda: 1,
    )
    with caplog.at_level("INFO"):
        payload = client.place_order(symbol="BTCUSDT", side="BUY", quantity=0.01)
    assert payload["orderId"] == 7
    assert "top-secret" not in caplog.text
    assert redact("token top-secret", ["top-secret"]) == "token ***"


def test_klines_parser_and_market_refresh():
    row = [1_700_000_000_000, "10", "12", "9", "11", "100", 1_700_000_059_999, "0", 1, "0", "0", "0"]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v3/klines":
            return httpx.Response(200, json=[row])
        if request.url.path == "/api/v3/ticker/price":
            return httpx.Response(200, json={"price": "11"})
        return httpx.Response(404, json={"msg": "missing"})

    http = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://testnet.binance.vision")
    client = BinanceSpotClient("https://testnet.binance.vision", http=http)
    engine = MarketDataEngine(client, ["BTCUSDT"], ["1h"])
    engine.refresh_all()
    candles = engine.get("BTCUSDT", "1h")
    assert candles[0].close == 11
    assert engine.last_price("BTCUSDT") == 11
    assert engine.last_error is None


def test_websocket_kline_parser():
    parsed = parse_kline_message(
        {
            "e": "kline",
            "k": {
                "t": 1,
                "T": 2,
                "s": "BTCUSDT",
                "i": "1m",
                "o": "1",
                "h": "3",
                "l": "0.5",
                "c": "2",
                "v": "8",
                "x": True,
            },
        }
    )
    assert parsed is not None
    candle, symbol, interval, closed = parsed
    assert symbol == "BTCUSDT"
    assert interval == "1m"
    assert closed is True
    assert candle.high == 3


def test_resample_builds_higher_timeframe_bars():
    base = synthetic_candles(count=8, interval="15m", start=100, volatility=0, drift=0)
    grouped = resample(base, 3_600_000)
    assert len(grouped) == 2
    assert grouped[0].open == base[0].open
    assert grouped[0].close == base[3].close
    assert grouped[0].high == pytest.approx(max(candle.high for candle in base[:4]))
    assert grouped[0].volume == pytest.approx(sum(candle.volume for candle in base[:4]))
