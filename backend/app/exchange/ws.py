"""Binance kline websocket parsing.

The polling engine is the default market-data path. This parser supports an
optional closed-candle stream.
"""

from __future__ import annotations

import json
from typing import Any

from app.domain import Candle


def stream_url(base_ws: str, symbol: str, interval: str) -> str:
    return f"{base_ws.rstrip('/')}/{symbol.lower()}@kline_{interval}"


def parse_kline_message(message: str | dict[str, Any]) -> tuple[Candle, str, str, bool] | None:
    payload = json.loads(message) if isinstance(message, str) else message
    if payload.get("e") != "kline":
        return None
    kline = payload["k"]
    candle = Candle(
        open_time=int(kline["t"]),
        open=float(kline["o"]),
        high=float(kline["h"]),
        low=float(kline["l"]),
        close=float(kline["c"]),
        volume=float(kline["v"]),
        close_time=int(kline["T"]),
    )
    return candle, str(kline["s"]), str(kline["i"]), bool(kline["x"])
