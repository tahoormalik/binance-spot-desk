"""Technical indicators.

Formulas
--------
EMA: seed with the simple moving average, then k = 2 / (period + 1).
RSI: Wilder smoothing of gains and losses. Flat markets are 50. A series with
no losses is 100.
MACD: EMA(fast) - EMA(slow). The signal line is an EMA of the MACD line,
seeded on the first valid values.
Bollinger Bands: simple moving average and population standard deviation.
ATR: Wilder smoothing of true range. The first true range uses high - low.
VWAP: cumulative typical price (H+L+C)/3 weighted by volume.
"""

from __future__ import annotations

import numpy as np


def _as_float(values: np.ndarray | list[float]) -> np.ndarray:
    return np.asarray(values, dtype=float)


def ema(values: np.ndarray | list[float], period: int) -> np.ndarray:
    data = _as_float(values)
    out = np.full(data.shape, np.nan)
    if period <= 0 or data.size < period:
        return out
    alpha = 2.0 / (period + 1.0)
    prev = float(np.mean(data[:period]))
    out[period - 1] = prev
    for index in range(period, data.size):
        prev = data[index] * alpha + prev * (1.0 - alpha)
        out[index] = prev
    return out


def ema_from_first_valid(values: np.ndarray, period: int) -> np.ndarray:
    """EMA that starts at the first finite observation."""

    data = _as_float(values)
    out = np.full(data.shape, np.nan)
    valid = np.flatnonzero(~np.isnan(data))
    if valid.size < period:
        return out
    start = int(valid[0])
    out[start:] = ema(data[start:], period)
    return out


def wilder_smooth(values: np.ndarray | list[float], period: int) -> np.ndarray:
    data = _as_float(values)
    out = np.full(data.shape, np.nan)
    if period <= 0 or data.size < period:
        return out
    prev = float(np.mean(data[:period]))
    out[period - 1] = prev
    for index in range(period, data.size):
        prev = (prev * (period - 1) + data[index]) / period
        out[index] = prev
    return out


def rsi(closes: np.ndarray | list[float], period: int = 14) -> np.ndarray:
    data = _as_float(closes)
    out = np.full(data.shape, np.nan)
    if period <= 0 or data.size <= period:
        return out
    delta = np.diff(data)
    gains = np.clip(delta, 0.0, None)
    losses = np.clip(-delta, 0.0, None)
    avg_gain = wilder_smooth(gains, period)
    avg_loss = wilder_smooth(losses, period)
    for index in range(period, data.size):
        gain = avg_gain[index - 1]
        loss = avg_loss[index - 1]
        if np.isnan(gain) or np.isnan(loss):
            continue
        if gain == 0.0 and loss == 0.0:
            out[index] = 50.0
        elif loss == 0.0:
            out[index] = 100.0
        else:
            relative = gain / loss
            out[index] = 100.0 - (100.0 / (1.0 + relative))
    return out


def macd(
    closes: np.ndarray | list[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    data = _as_float(closes)
    line = ema(data, fast) - ema(data, slow)
    signal_line = ema_from_first_valid(line, signal)
    histogram = line - signal_line
    return line, signal_line, histogram


def bollinger(
    values: np.ndarray | list[float],
    period: int = 20,
    deviations: float = 2.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    data = _as_float(values)
    middle = np.full(data.shape, np.nan)
    upper = np.full(data.shape, np.nan)
    lower = np.full(data.shape, np.nan)
    if period <= 0 or data.size < period:
        return middle, upper, lower
    for index in range(period - 1, data.size):
        window = data[index - period + 1 : index + 1]
        mid = float(np.mean(window))
        spread = float(np.std(window, ddof=0))
        middle[index] = mid
        upper[index] = mid + deviations * spread
        lower[index] = mid - deviations * spread
    return middle, upper, lower


def true_range(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    ranges = np.empty(close.shape, dtype=float)
    ranges[0] = high[0] - low[0]
    for index in range(1, close.size):
        ranges[index] = max(
            high[index] - low[index],
            abs(high[index] - close[index - 1]),
            abs(low[index] - close[index - 1]),
        )
    return ranges


def atr(
    high: np.ndarray | list[float],
    low: np.ndarray | list[float],
    close: np.ndarray | list[float],
    period: int = 14,
) -> np.ndarray:
    highs = _as_float(high)
    lows = _as_float(low)
    closes = _as_float(close)
    return wilder_smooth(true_range(highs, lows, closes), period)


def vwap(
    high: np.ndarray | list[float],
    low: np.ndarray | list[float],
    close: np.ndarray | list[float],
    volume: np.ndarray | list[float],
) -> np.ndarray:
    highs = _as_float(high)
    lows = _as_float(low)
    closes = _as_float(close)
    volumes = _as_float(volume)
    typical = (highs + lows + closes) / 3.0
    cumulative_volume = np.cumsum(volumes)
    cumulative_value = np.cumsum(typical * volumes)
    out = np.full(closes.shape, np.nan)
    mask = cumulative_volume > 0
    out[mask] = cumulative_value[mask] / cumulative_volume[mask]
    return out


def last_finite(values: np.ndarray) -> float | None:
    if values.size == 0 or np.isnan(values[-1]):
        return None
    return float(values[-1])


def sma(values: np.ndarray | list[float], period: int) -> np.ndarray:
    data = _as_float(values)
    out = np.full(data.shape, np.nan)
    if period <= 0 or data.size < period:
        return out
    for index in range(period - 1, data.size):
        window = data[index - period + 1 : index + 1]
        if np.isnan(window).any():
            continue
        out[index] = float(np.mean(window))
    return out


def stoch_rsi(
    closes: np.ndarray | list[float],
    rsi_period: int = 14,
    stoch_period: int = 14,
    smooth_k: int = 3,
    smooth_d: int = 3,
) -> tuple[np.ndarray, np.ndarray]:
    """Stochastic RSI. Returns the %K and %D lines on a 0-100 scale."""

    relative = rsi(closes, rsi_period)
    raw = np.full(relative.shape, np.nan)
    for index in range(stoch_period - 1, relative.size):
        window = relative[index - stoch_period + 1 : index + 1]
        if np.isnan(window).any():
            continue
        low = float(np.min(window))
        high = float(np.max(window))
        raw[index] = 0.0 if high == low else (relative[index] - low) / (high - low) * 100.0
    k_line = sma(raw, smooth_k)
    d_line = sma(k_line, smooth_d)
    return k_line, d_line


def obv(close: np.ndarray | list[float], volume: np.ndarray | list[float]) -> np.ndarray:
    closes = _as_float(close)
    volumes = _as_float(volume)
    out = np.zeros(closes.shape, dtype=float)
    if closes.size == 0:
        return out
    out[0] = volumes[0]
    for index in range(1, closes.size):
        if closes[index] > closes[index - 1]:
            out[index] = out[index - 1] + volumes[index]
        elif closes[index] < closes[index - 1]:
            out[index] = out[index - 1] - volumes[index]
        else:
            out[index] = out[index - 1]
    return out


def adx(
    high: np.ndarray | list[float],
    low: np.ndarray | list[float],
    close: np.ndarray | list[float],
    period: int = 14,
) -> np.ndarray:
    """Wilder ADX. Values sit on a 0-100 scale once the seed is available."""

    highs = _as_float(high)
    lows = _as_float(low)
    closes = _as_float(close)
    out = np.full(closes.shape, np.nan)
    if closes.size <= period + 1:
        return out
    up_move = np.diff(highs)
    down_move = -np.diff(lows)
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    tr = true_range(highs, lows, closes)[1:]
    smooth_tr = wilder_smooth(tr, period)
    smooth_plus = wilder_smooth(plus_dm, period)
    smooth_minus = wilder_smooth(minus_dm, period)
    dx = np.full(tr.shape, np.nan)
    for index in range(tr.size):
        denominator = smooth_tr[index]
        if np.isnan(denominator) or denominator == 0 or np.isnan(smooth_plus[index]) or np.isnan(smooth_minus[index]):
            continue
        plus_di = 100.0 * smooth_plus[index] / denominator
        minus_di = 100.0 * smooth_minus[index] / denominator
        total = plus_di + minus_di
        dx[index] = 0.0 if total == 0 else 100.0 * abs(plus_di - minus_di) / total
    smoothed = wilder_smooth(np.nan_to_num(dx, nan=0.0), period)
    # Shift by one because DM/TR start at the second candle. Leading values stay empty
    # until both Wilder seeds exist.
    for index in range(smoothed.size):
        if np.isnan(dx[index]):
            continue
        out[index + 1] = smoothed[index]
    return out
