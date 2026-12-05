from datetime import datetime, timezone

import numpy as np
import pytest

from app.domain import Candle
from app.indicators.core import atr, bollinger, ema, macd, rsi, vwap
from app.indicators.multi_timeframe import analyze
from app.strategy.reference import decide


def test_ema_matches_hand_calculation():
    result = ema([1, 2, 3, 4, 5], 3)
    assert np.isnan(result[0])
    assert np.isnan(result[1])
    assert result[2] == pytest.approx(2.0)
    assert result[3] == pytest.approx(3.0)
    assert result[4] == pytest.approx(4.0)


def test_rsi_is_50_when_flat_and_100_when_rising():
    flat = rsi([10, 10, 10, 10, 10], period=2)
    assert flat[-1] == pytest.approx(50.0)
    rising = rsi([1, 2, 3, 4, 5, 6], period=2)
    assert rising[-1] == pytest.approx(100.0)


def test_macd_line_is_the_ema_difference():
    closes = np.arange(1, 80, dtype=float)
    line, signal, histogram = macd(closes)
    expected = ema(closes, 12) - ema(closes, 26)
    np.testing.assert_allclose(line, expected, equal_nan=True)
    assert signal[-1] == pytest.approx(ema(line[~np.isnan(line)], 9)[-1])
    assert histogram[-1] == pytest.approx(line[-1] - signal[-1])


def test_bollinger_population_bands():
    middle, upper, lower = bollinger([1, 2, 3, 4, 5], period=5, deviations=2)
    spread = 2 * np.sqrt(2)
    assert middle[-1] == pytest.approx(3.0)
    assert upper[-1] == pytest.approx(3 + spread)
    assert lower[-1] == pytest.approx(3 - spread)


def test_atr_wilder_seed():
    values = atr([10, 12, 11], [8, 9, 9], [9, 11, 10], period=3)
    assert values[-1] == pytest.approx(7 / 3)


def test_vwap_weights_typical_price():
    values = vwap([3, 4], [1, 2], [2, 3], [10, 10])
    assert values[0] == pytest.approx(2.0)
    assert values[1] == pytest.approx(2.5)


def _trend(count: int, growth: float) -> list[Candle]:
    price = 100.0
    start = int(datetime(2024, 6, 1, tzinfo=timezone.utc).timestamp() * 1000)
    step = 3_600_000
    candles: list[Candle] = []
    for index in range(count):
        close = price * growth
        open_time = start + index * step
        candles.append(
            Candle(
                open_time=open_time,
                open=price,
                high=max(price, close) * 1.001,
                low=min(price, close) * 0.999,
                close=close,
                volume=50.0,
                close_time=open_time + step - 1,
            )
        )
        price = close
    return candles


def test_multitimeframe_regime_blocks_longs_when_higher_timeframe_is_bearish():
    bullish = analyze({"4h": _trend(80, 1.004)})
    bearish = analyze({"4h": _trend(80, 0.996), "15m": _trend(80, 1.004)})
    assert bullish.regime == "bullish"
    assert bullish.bias == "long"
    assert decide(bullish, has_position=False, trigger_interval="4h") is not None
    assert bearish.regime == "bearish"
    assert bearish.bias == "flat"
    assert decide(bearish, has_position=False, trigger_interval="15m") is None
    assert "bearish" in bearish.narrative
