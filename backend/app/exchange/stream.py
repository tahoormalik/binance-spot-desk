"""Reconnect policy for the market-data websocket.

The supervisor is dependency-injected so tests can fail a connection without
opening a socket. Backoff is capped. A successful connection resets the count.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def backoff_seconds(attempt: int, base: float = 1.0, cap: float = 30.0) -> float:
    if attempt < 1:
        return 0.0
    return min(cap, base * (2 ** (attempt - 1)))


class StreamSupervisor:
    def __init__(self, connect, on_message, sleep) -> None:
        self.connect = connect
        self.on_message = on_message
        self.sleep = sleep
        self.failures = 0
        self.connected = False

    async def run_once(self) -> None:
        try:
            socket = await self.connect()
            self.connected = True
            self.failures = 0
            async for message in socket:
                self.on_message(message)
        except Exception as exc:
            self.connected = False
            self.failures += 1
            delay = backoff_seconds(self.failures)
            logger.warning("market stream interrupted (%s); retry in %.1fs", type(exc).__name__, delay)
            await self.sleep(delay)
            raise
