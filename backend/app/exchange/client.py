"""Binance Spot REST client.

Public market data works without keys. Signed requests require testnet
credentials from the environment. Orders to production hosts are refused.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from collections.abc import Callable
from urllib.parse import urlencode

import httpx

from app.domain import Candle
from app.errors import BinanceError
from app.safety import assert_host_allows_order

logger = logging.getLogger(__name__)


def format_quantity(value: float) -> str:
    text = f"{value:.8f}".rstrip("0").rstrip(".")
    return text or "0"


def parse_kline(row: list) -> Candle:
    return Candle(
        open_time=int(row[0]),
        open=float(row[1]),
        high=float(row[2]),
        low=float(row[3]),
        close=float(row[4]),
        volume=float(row[5]),
        close_time=int(row[6]),
    )


class BinanceSpotClient:
    def __init__(
        self,
        base_url: str,
        api_key: str = "",
        api_secret: str = "",
        http: httpx.Client | None = None,
        timeout: float = 10.0,
        clock: Callable[[], int] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.api_secret = api_secret
        self._owns_client = http is None
        self._client = http or httpx.Client(base_url=self.base_url, timeout=timeout)
        self._clock = clock or (lambda: int(time.time() * 1000))

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def ping(self) -> bool:
        self._public("GET", "/api/v3/ping")
        return True

    def server_time(self) -> int:
        payload = self._public("GET", "/api/v3/time")
        return int(payload["serverTime"])

    def ticker_price(self, symbol: str) -> float:
        payload = self._public("GET", "/api/v3/ticker/price", {"symbol": symbol.upper()})
        return float(payload["price"])

    def depth(self, symbol: str, limit: int = 20) -> dict:
        payload = self._public("GET", "/api/v3/depth", {"symbol": symbol.upper(), "limit": limit})
        if not isinstance(payload, dict):
            raise BinanceError("Unexpected depth payload.")
        return payload

    def exchange_info(self, symbol: str) -> dict:
        payload = self._public("GET", "/api/v3/exchangeInfo", {"symbol": symbol.upper()})
        if not isinstance(payload, dict):
            raise BinanceError("Unexpected exchange info payload.")
        return payload

    def account(self) -> dict:
        if not self.api_key or not self.api_secret:
            raise BinanceError("API credentials are not configured.")
        return self._signed("GET", "/api/v3/account", {})

    def klines(self, symbol: str, interval: str, limit: int = 500) -> list[Candle]:
        payload = self._public(
            "GET",
            "/api/v3/klines",
            {"symbol": symbol.upper(), "interval": interval, "limit": limit},
        )
        if not isinstance(payload, list):
            raise BinanceError("Unexpected kline payload.")
        return [parse_kline(row) for row in payload]

    def place_order(
        self,
        *,
        symbol: str,
        side: str,
        quantity: float,
        order_type: str = "MARKET",
        allow_live: bool = False,
    ) -> dict:
        """Send a spot order. Production hosts are refused even when allow_live is set."""

        assert_host_allows_order(self.base_url, allow_live=allow_live)
        if not self.api_key or not self.api_secret:
            raise BinanceError("API credentials are not configured.")
        params = {
            "symbol": symbol.upper(),
            "side": side.upper(),
            "type": order_type,
            "quantity": format_quantity(quantity),
        }
        return self._signed("POST", "/api/v3/order", params)

    def _public(self, method: str, path: str, params: dict | None = None):
        response = self._client.request(method, path, params=params)
        logger.info("binance %s %s -> %s", method, path, response.status_code)
        return _decode(response)

    def _signed(self, method: str, path: str, params: dict) -> dict:
        signed = dict(params)
        signed["timestamp"] = self._clock()
        signed["recvWindow"] = 5000
        query = urlencode(signed)
        signature = hmac.new(self.api_secret.encode(), query.encode(), hashlib.sha256).hexdigest()
        signed["signature"] = signature
        response = self._client.request(
            method,
            path,
            params=signed,
            headers={"X-MBX-APIKEY": self.api_key},
        )
        logger.info("binance %s %s -> %s", method, path, response.status_code)
        payload = _decode(response)
        if not isinstance(payload, dict):
            raise BinanceError("Unexpected order payload.")
        return payload


def _decode(response: httpx.Response):
    try:
        payload = response.json()
    except ValueError as exc:
        raise BinanceError(f"Binance returned a non-JSON response ({response.status_code}).", response.status_code) from exc
    if response.status_code >= 400:
        message = payload.get("msg", response.text) if isinstance(payload, dict) else response.text
        raise BinanceError(str(message), response.status_code)
    return payload
