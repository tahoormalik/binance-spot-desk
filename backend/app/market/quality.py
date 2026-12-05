"""Candle integrity checks used before a signal or an entry."""

from __future__ import annotations

from app.domain import Candle
from app.market.synthetic import INTERVAL_MS


def drop_incomplete(candles: list[Candle], now_ms: int | None = None) -> list[Candle]:
    if not candles or now_ms is None:
        return list(candles)
    if candles[-1].close_time > now_ms:
        return list(candles[:-1])
    return list(candles)


def merge_candles(existing: list[Candle], incoming: list[Candle]) -> tuple[list[Candle], int]:
    """Keep one candle per open time. Incoming values replace duplicates."""

    book = {candle.open_time: candle for candle in existing}
    duplicates = 0
    for candle in incoming:
        if candle.open_time in book:
            duplicates += 1
        book[candle.open_time] = candle
    return [book[key] for key in sorted(book)], duplicates


def missing_open_times(candles: list[Candle], interval: str) -> list[int]:
    step = INTERVAL_MS[interval]
    if len(candles) < 2:
        return []
    missing: list[int] = []
    for previous, current in zip(candles, candles[1:]):
        cursor = previous.open_time + step
        while cursor < current.open_time:
            missing.append(cursor)
            cursor += step
            if len(missing) > 50:
                return missing
    return missing


def is_stale(last_close_time: int | None, now_ms: int, interval: str, allowed_gaps: int = 2) -> bool:
    if last_close_time is None:
        return True
    step = INTERVAL_MS[interval]
    return now_ms - last_close_time > step * (allowed_gaps + 1)
