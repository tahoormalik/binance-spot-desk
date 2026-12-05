from datetime import datetime, timezone

import pytest

from app.backtest.costs import CostModel
from app.backtest.engine import ScheduledStrategy, candles_asof, run_backtest
from app.domain import Candle, Intent, PaperState
from app.errors import RiskLimitBreached
from app.paper.broker import PaperBroker
from app.risk.manager import RiskManager


def _candle(index: int, open_: float, high: float, low: float, close: float) -> Candle:
    start = int(datetime(2024, 1, 15, tzinfo=timezone.utc).timestamp() * 1000)
    step = 60_000
    open_time = start + index * step
    return Candle(open_time, open_, high, low, close, 10.0, open_time + step - 1)


def test_costs_are_adverse():
    cost = CostModel(fee_bps=10, slippage_bps=5)
    assert cost.fill_price(100, "BUY") == pytest.approx(100.05)
    assert cost.fill_price(100, "SELL") == pytest.approx(99.95)
    assert cost.fee(1_000) == pytest.approx(1.0)


def test_position_size_caps_risk_at_one_percent():
    risk = RiskManager(0.01, 0.02)
    quantity = risk.size_long(equity=10_000, cash=10_000, entry=100, stop=90, fee_bps=0)
    assert quantity * (100 - 90) == pytest.approx(100, abs=1e-4)
    with pytest.raises(RiskLimitBreached):
        risk.validate_long(10_000, 100, 90, quantity=20)


def test_daily_loss_limit():
    risk = RiskManager(0.01, 0.02)
    assert risk.daily_loss_breached(10_000, 9_800) is True
    assert risk.daily_loss_breached(10_000, 9_801) is False


def test_backtest_charges_slippage_and_fees_and_ends_flat():
    candles = [
        _candle(0, 100, 101, 99, 100),
        _candle(1, 100, 101, 99, 100),
        _candle(2, 100, 101, 99, 100),
        _candle(3, 100, 101, 99, 100),
        _candle(4, 110, 111, 109, 110),
    ]
    strategy = ScheduledStrategy(
        {
            1: Intent("BUY", stop_price=90, reason="enter"),
            3: Intent("SELL", reason="exit"),
        }
    )
    result = run_backtest(
        {"1m": candles},
        "1m",
        strategy,
        initial_equity=10_000,
        fee_bps=10,
        slippage_bps=5,
        risk_per_trade=0.01,
        daily_loss_limit=0.02,
    )
    entry = 100 * (1 + 5 / 10_000)
    stop = 90
    quantity = (10_000 * 0.01) / (entry - stop)
    quantity = int(quantity * 100_000_000) / 100_000_000
    entry_fee = quantity * entry * (10 / 10_000)
    exit_fill = 110 * (1 - 5 / 10_000)
    exit_fee = quantity * exit_fill * (10 / 10_000)
    pnl = (exit_fill - entry) * quantity - entry_fee - exit_fee
    assert result.trades[0].entry_price == pytest.approx(entry)
    assert result.trades[0].exit_price == pytest.approx(exit_fill)
    assert result.trades[0].quantity == pytest.approx(quantity)
    assert result.trades[0].pnl == pytest.approx(pnl)
    assert result.fees_paid == pytest.approx(entry_fee + exit_fee)
    assert result.ending_equity == pytest.approx(10_000 + pnl)
    assert result.trades[0].pnl > 0


def test_gap_through_stop_trips_the_daily_loss_limit():
    candles = [
        _candle(0, 100, 100, 100, 100),
        _candle(1, 100, 100, 100, 100),
        _candle(2, 100, 100, 99.5, 100),
        _candle(3, 90, 90, 90, 90),
        _candle(4, 90, 90, 90, 90),
    ]
    strategy = ScheduledStrategy(
        {
            1: Intent("BUY", stop_price=99, reason="enter"),
            3: Intent("BUY", stop_price=80, reason="should be blocked"),
        }
    )
    result = run_backtest(
        {"1m": candles},
        "1m",
        strategy,
        initial_equity=10_000,
        fee_bps=0,
        slippage_bps=0,
        risk_per_trade=0.01,
        daily_loss_limit=0.02,
    )
    assert len(result.trades) == 1
    assert result.trades[0].exit_price == pytest.approx(90)
    assert result.trades[0].reason == "Stop loss."
    assert result.ending_equity == pytest.approx(9_000)
    assert result.entries_blocked >= 1


def test_asof_hides_future_candles():
    candles = [_candle(0, 1, 1, 1, 1), _candle(1, 1, 1, 1, 1), _candle(2, 1, 1, 1, 1)]
    visible = candles_asof(candles, candles[1].close_time)
    assert len(visible) == 2


def test_paper_broker_blocks_entries_after_the_daily_loss():
    now = datetime(2024, 1, 15, tzinfo=timezone.utc)
    state = PaperState(cash=9_700, day_start_equity=10_000, day_key=now.date().isoformat())
    broker = PaperBroker(state, CostModel(0, 0), RiskManager())
    with pytest.raises(RiskLimitBreached):
        broker.buy("BTCUSDT", 100, now, {"BTCUSDT": 100}, stop=90, quantity=1)
