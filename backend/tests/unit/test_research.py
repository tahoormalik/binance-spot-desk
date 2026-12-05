from datetime import datetime, timezone

import numpy as np
import pytest

from app.analysis.regime import classify
from app.ai.analyst import local_review
from app.domain import Candle
from app.exchange.rules import SymbolRules, parse_symbol_rules
from app.exchange.stream import backoff_seconds
from app.indicators.core import adx, obv, sma, stoch_rsi
from app.market.quality import is_stale, merge_candles, missing_open_times
from app.errors import RiskLimitBreached
from app.risk.manager import RiskManager
from app.strategy.library import evaluate


def _trend(count: int, growth: float) -> list[Candle]:
    price = 100.0
    start = int(datetime(2024, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
    step = 3_600_000
    candles = []
    for index in range(count):
        close = price * growth
        open_time = start + index * step
        candles.append(
            Candle(open_time, price, max(price, close) * 1.002, min(price, close) * 0.998, close, 80 + index % 5, open_time + step - 1)
        )
        price = close
    return candles


def test_sma_obv_and_stoch_rsi_are_bounded():
    assert sma([1, 2, 3, 4], 2)[-1] == pytest.approx(3.5)
    assert obv([1, 2, 2, 1], [10, 5, 4, 3])[-1] == pytest.approx(10 + 5 + 0 - 3)
    k_line, _ = stoch_rsi(np.linspace(1, 40, 40))
    finite = k_line[~np.isnan(k_line)]
    assert finite.size
    assert finite.min() >= -1e-6
    assert finite.max() <= 100 + 1e-6


def test_adx_is_higher_in_a_trend_than_in_noise():
    trend = _trend(80, 1.01)
    noise = []
    price = 100.0
    start = int(datetime(2024, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
    for index in range(80):
        close = price + (1 if index % 2 == 0 else -1)
        open_time = start + index * 3_600_000
        noise.append(Candle(open_time, price, max(price, close) + 0.2, min(price, close) - 0.2, close, 10, open_time + 3_600_000 - 1))
        price = close
    trend_adx = adx([c.high for c in trend], [c.low for c in trend], [c.close for c in trend])[-1]
    noise_adx = adx([c.high for c in noise], [c.low for c in noise], [c.close for c in noise])[-1]
    assert 0 <= trend_adx <= 100
    assert trend_adx > noise_adx


def test_regime_and_strategies_stay_flat_in_a_downtrend():
    candles = _trend(220, 0.997)
    regime = classify(candles)
    assert regime.trend in {"strong_bearish", "weak_bearish", "sideways"}
    signals = evaluate("BTCUSDT", candles, candles)
    assert all(item.action != "BUY" or item.strategy == "bollinger_reversion" for item in signals)
    assert all(item.strategy != "ema_trend" or item.action == "HOLD" for item in signals)


def test_uptrend_can_propose_without_inventing_a_win_rate():
    candles = _trend(220, 1.004)
    signals = evaluate("BTCUSDT", candles, candles)
    buys = [item for item in signals if item.action == "BUY"]
    for item in buys:
        assert item.stop_loss < item.entry
        assert item.take_profit > item.entry
        assert item.risk_reward > 0
    review = local_review(signals, classify(candles).as_dict())
    assert review["source"] == "local"
    assert "forecast" not in review["summary"].lower()


def test_candle_quality_and_symbol_rules():
    first = _trend(3, 1.0)
    # Force a gap by jumping the third open time.
    gapped = [first[0], first[2]]
    gapped[1] = Candle(
        first[0].open_time + 2 * 3_600_000,
        1, 1, 1, 1, 1,
        first[0].open_time + 3 * 3_600_000 - 1,
    )
    assert missing_open_times(gapped, "1h") == [first[0].open_time + 3_600_000]
    merged, duplicates = merge_candles(first[:1], first[:1])
    assert duplicates == 1
    assert len(merged) == 1
    assert is_stale(None, 1, "1h")
    rules = parse_symbol_rules(
        {"symbols": [{"symbol": "BTCUSDT", "filters": [
            {"filterType": "LOT_SIZE", "minQty": "0.001", "stepSize": "0.001"},
            {"filterType": "MIN_NOTIONAL", "minNotional": "10"},
            {"filterType": "PRICE_FILTER", "tickSize": "0.01"},
        ]}]}
    )
    assert rules.problems(0.0001, 100)
    assert SymbolRules("BTCUSDT", 0.001, 0.001, 5, 0.01).problems(0.1, 100) == []


def test_limit_order_waits_for_price_then_stop_closes_it():
    from fastapi.testclient import TestClient

    from app.bootstrap import create_app
    from app.config import Settings

    settings = Settings(_env_file=None, database_url="sqlite:///:memory:", market_autostart=False)
    with TestClient(create_app(settings)) as client:
        market = client.app.state.platform.market
        market._prices["BTCUSDT"] = 100.0
        created = client.post(
            "/api/paper/working",
            json={"symbol": "BTCUSDT", "side": "BUY", "order_type": "limit", "limit_price": 90, "stop_price": 70, "take_profit": 120, "quantity": 0.01},
        )
        assert created.status_code == 200
        assert client.get("/api/paper/account").json()["positions"] == []
        market._prices["BTCUSDT"] = 89.0
        held = client.get("/api/paper/account").json()
        assert held["positions"][0]["symbol"] == "BTCUSDT"
        market._prices["BTCUSDT"] = 69.0
        closed = client.get("/api/paper/account").json()
        assert closed["positions"] == []
        assert closed["realized_pnl"] != 0


def test_portfolio_limits_and_backoff():
    risk = RiskManager(max_positions=1, max_consecutive_losses=2)
    with pytest.raises(RiskLimitBreached):
        risk.check_new_entry(
            open_symbols=["ETHUSDT"],
            symbol="BTCUSDT",
            equity=10_000,
            invested=100,
            new_notional=100,
            consecutive_losses=0,
        )
    assert backoff_seconds(1) == 1
    assert backoff_seconds(3) == 4
    assert backoff_seconds(10) == 30
