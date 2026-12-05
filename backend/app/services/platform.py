"""Application service used by the HTTP API."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from app.backtest.costs import CostModel
from app.backtest.engine import run_backtest
from app.backtest.metrics import summarize, walk_forward
from app.config import Settings
from app.domain import Candle
from app.errors import (
    ApprovalRequired,
    BinanceError,
    KillSwitchEngaged,
    LiveTradingDisabled,
    RiskLimitBreached,
    TradingError,
)
from app.exchange.client import BinanceSpotClient
from app.execution.router import ExecutionRouter
from app.indicators.multi_timeframe import analyze
from app.market.engine import MarketDataEngine
from app.market.synthetic import INTERVAL_MS, synthetic_candles
from app.monitoring.shutdown import RESUME_PHRASE
from app.paper.broker import PaperBroker
from app.risk.manager import RiskManager
from app.storage import repository as repo
from app.storage.schema import OrderRow
from app.strategy.reference import ReferenceStrategy, decide

logger = logging.getLogger(__name__)


def resample(candles: list[Candle], target_ms: int) -> list[Candle]:
    if not candles:
        return []
    current: dict | None = None
    grouped: list[Candle] = []
    for candle in candles:
        bucket = candle.open_time // target_ms * target_ms
        if current is None or current["open_time"] != bucket:
            if current is not None:
                grouped.append(Candle(**current))
            current = {
                "open_time": bucket,
                "open": candle.open,
                "high": candle.high,
                "low": candle.low,
                "close": candle.close,
                "volume": candle.volume,
                "close_time": bucket + target_ms - 1,
            }
        else:
            current["high"] = max(current["high"], candle.high)
            current["low"] = min(current["low"], candle.low)
            current["close"] = candle.close
            current["volume"] += candle.volume
    if current is not None:
        grouped.append(Candle(**current))
    return grouped


def higher_timeframes(candles: list[Candle], interval: str) -> dict[str, list[Candle]]:
    base = INTERVAL_MS.get(interval)
    if base is None:
        return {}
    frames: dict[str, list[Candle]] = {}
    for name, millis in INTERVAL_MS.items():
        if millis <= base or millis % base != 0:
            continue
        grouped = resample(candles, millis)
        if len(grouped) >= 60:
            frames[name] = grouped
    return frames


class Platform:
    def __init__(
        self,
        settings: Settings,
        session_factory,
        market: MarketDataEngine,
        client: BinanceSpotClient,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.market = market
        self.client = client
        self.cost = CostModel(settings.default_fee_bps, settings.default_slippage_bps)
        self.risk = RiskManager(
            settings.max_risk_per_trade,
            settings.max_daily_loss,
            max_positions=settings.max_positions,
            max_exposure=settings.max_exposure,
            max_consecutive_losses=settings.max_consecutive_losses,
        )
        self.router = ExecutionRouter(settings, client)
        self.metrics = {"orders_filled": 0, "orders_rejected": 0, "signals_created": 0, "shutdowns": 0}

    def health(self) -> dict:
        database = "ok"
        engaged = False
        reason = ""
        try:
            with self.session_factory() as session:
                engaged = repo.kill_engaged(session)
                from app.storage.schema import KillSwitchRow

                row = session.get(KillSwitchRow, 1)
                reason = row.reason if row else ""
        except Exception as exc:
            database = "error"
            logger.warning("health check database failure: %s", exc)
        return {
            "status": "ok" if database == "ok" else "degraded",
            "execution_mode": self.settings.execution_mode,
            "live_trading_enabled": False,
            "live_trading_requested": self.settings.live_trading_enabled,
            "live_trading_sealed": True,
            "testnet": True,
            "kill_switch": engaged,
            "kill_switch_reason": reason,
            "database": database,
            "market": self.market.snapshot(),
            "metrics": self.metrics,
            "credentials_configured": bool(self.settings.binance_api_key and self.settings.binance_api_secret),
            "risk": {
                "max_risk_per_trade": self.settings.max_risk_per_trade,
                "max_daily_loss": self.settings.max_daily_loss,
            },
        }

    def candles(self, symbol: str, interval: str, limit: int, source: str) -> dict:
        symbol = symbol.upper()
        if interval not in INTERVAL_MS:
            raise TradingError(f"Unsupported interval {interval}.")
        if source == "synthetic":
            rows = synthetic_candles(count=limit, interval=interval, seed=7)
        elif source == "cache":
            rows = self.market.get(symbol, interval)[-limit:]
        elif source == "testnet":
            rows = self.client.klines(symbol, interval, limit=limit)
        else:
            raise TradingError("Source must be synthetic, cache, or testnet.")
        return {"symbol": symbol, "interval": interval, "source": source, "candles": [row.as_dict() for row in rows]}

    def analysis(self, symbol: str, source: str) -> dict:
        symbol = symbol.upper()
        frames = self._frames(symbol, source)
        view = analyze(frames)
        trigger = min(frames, key=lambda item: INTERVAL_MS.get(item, 0))
        with self.session_factory() as session:
            state = repo.load_paper(session)
            has_position = symbol in state.positions
            intent = decide(view, has_position, trigger)
            action = intent.action if intent else "HOLD"
            reason = intent.reason if intent else "No entry or exit condition is active."
            if intent is not None:
                repo.add_signal(
                    session,
                    symbol=symbol,
                    action=action,
                    regime=view.regime,
                    reason=reason,
                    payload_json=json.dumps({"narrative": view.narrative, "bias": view.bias}),
                )
                self.metrics["signals_created"] += 1
                session.commit()
        payload = view.as_dict()
        payload.update(
            {
                "symbol": symbol,
                "source": source,
                "action": action,
                "signal_reason": reason,
                "has_position": has_position,
            }
        )
        return payload

    def run_backtest(
        self,
        symbol: str,
        interval: str,
        source: str,
        bars: int,
        seed: int,
        initial_equity: float,
        fee_bps: float,
        slippage_bps: float,
    ) -> dict:
        symbol = symbol.upper()
        if interval not in INTERVAL_MS:
            raise TradingError(f"Unsupported interval {interval}.")
        if source == "synthetic":
            candles = synthetic_candles(count=bars, interval=interval, seed=seed)
        elif source == "testnet":
            candles = self.client.klines(symbol, interval, limit=bars)
        else:
            raise TradingError("Backtest source must be synthetic or testnet.")
        frames = {interval: candles, **higher_timeframes(candles, interval)}
        result = run_backtest(
            frames,
            interval,
            ReferenceStrategy(),
            initial_equity=initial_equity,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            risk_per_trade=self.settings.max_risk_per_trade,
            daily_loss_limit=self.settings.max_daily_loss,
        )
        summary = result.as_dict()
        summary["metrics"] = summarize(result, candles, interval)
        summary["walk_forward"] = walk_forward(
            candles,
            interval,
            ReferenceStrategy(),
            initial_equity=initial_equity,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            risk_per_trade=self.settings.max_risk_per_trade,
            daily_loss_limit=self.settings.max_daily_loss,
        )
        summary.update({"symbol": symbol, "interval": interval, "source": source, "seed": seed})
        with self.session_factory() as session:
            row = repo.add_backtest(
                session,
                symbol=symbol,
                interval=interval,
                source=source,
                initial_equity=result.initial_equity,
                ending_equity=result.ending_equity,
                total_return=result.total_return,
                max_drawdown=result.max_drawdown,
                trade_count=len(result.trades),
                summary_json=json.dumps(summary),
            )
            repo.add_performance(
                session,
                source="backtest",
                equity=result.ending_equity,
                cash=result.ending_equity,
                realized_pnl=result.ending_equity - result.initial_equity,
                daily_pnl=0.0,
                meta_json=json.dumps({"backtest_id": row.id, "symbol": symbol}),
            )
            session.commit()
            summary["id"] = row.id
        return summary

    def get_backtest(self, backtest_id: int) -> dict:
        with self.session_factory() as session:
            row = repo.get_backtest(session, backtest_id)
            payload = json.loads(row.summary_json)
            payload["id"] = row.id
            return payload

    def list_backtests(self) -> list[dict]:
        with self.session_factory() as session:
            return [
                {
                    "id": row.id,
                    "created_at": row.created_at.isoformat(),
                    "symbol": row.symbol,
                    "interval": row.interval,
                    "source": row.source,
                    "total_return": row.total_return,
                    "max_drawdown": row.max_drawdown,
                    "trade_count": row.trade_count,
                    "ending_equity": row.ending_equity,
                }
                for row in repo.list_backtests(session)
            ]

    def propose(self, payload: dict) -> dict:
        mode = payload["mode"]
        if mode not in {"paper", "testnet", "live"}:
            raise TradingError("Mode must be paper, testnet, or live.")
        with self.session_factory() as session:
            row = repo.create_order(
                session,
                symbol=payload["symbol"].upper(),
                side=payload["side"],
                quantity=payload.get("quantity"),
                stop_price=payload.get("stop_price"),
                reference_price=payload.get("reference_price"),
                mode=mode,
                status="pending",
                approval_status="pending",
                reason=payload.get("reason") or "",
                message="Waiting for operator approval.",
            )
            session.commit()
            return repo.order_dict(row)

    def list_orders(self) -> list[dict]:
        with self.session_factory() as session:
            return [repo.order_dict(row) for row in repo.list_orders(session)]

    def decide(self, order_id: int, approved: bool, note: str) -> dict:
        with self.session_factory() as session:
            row = repo.get_order(session, order_id)
            if row.status == "filled":
                raise TradingError("A filled ticket cannot be decided again.")
            row.approval_status = "approved" if approved else "rejected"
            row.status = "approved" if approved else "rejected"
            row.message = note or row.approval_status
            session.commit()
            return repo.order_dict(row)

    def execute(self, order_id: int, arming_token: str | None = None) -> dict:
        with self.session_factory() as session:
            if repo.kill_engaged(session):
                self.metrics["orders_rejected"] += 1
                raise KillSwitchEngaged(
                    "Emergency shutdown is engaged. All order routing is stopped. Resume the platform to manage positions."
                )
            order = repo.get_order(session, order_id)
            if order.status == "filled":
                raise TradingError("This ticket has already been filled.")
            if order.approval_status != "approved":
                self.metrics["orders_rejected"] += 1
                raise ApprovalRequired("Approve the ticket before it can be executed.")
            try:
                if order.mode == "paper":
                    result = self._execute_paper(session, order)
                elif order.mode == "testnet":
                    result = self._execute_testnet(session, order)
                elif order.mode == "live":
                    self.router.route_exchange_order(
                        mode="live",
                        symbol=order.symbol,
                        side=order.side,
                        quantity=order.quantity or 0.0,
                        approval_status=order.approval_status,
                        arming_token=arming_token,
                    )
                    raise LiveTradingDisabled("Live order dispatch is sealed in this build. No production order was sent.")
                else:
                    raise TradingError(f"Unknown execution mode {order.mode}.")
            except LiveTradingDisabled as exc:
                order.status = "blocked"
                order.message = str(exc)
                session.commit()
                self.metrics["orders_rejected"] += 1
                raise
            except (RiskLimitBreached, TradingError, BinanceError) as exc:
                order.status = "blocked"
                order.message = str(exc)
                session.commit()
                self.metrics["orders_rejected"] += 1
                raise
            session.commit()
            self.metrics["orders_filled"] += 1
            return result

    def paper_account(self) -> dict:
        self.sweep_working()
        with self.session_factory() as session:
            return self._account_view(session)

    def place_working(self, payload: dict) -> dict:
        symbol = str(payload["symbol"]).upper()
        side = str(payload["side"]).upper()
        order_type = str(payload.get("order_type", "limit"))
        if side not in {"BUY", "SELL"} or order_type not in {"limit", "protection"}:
            raise TradingError("Working orders are limit buys or protective sells.")
        with self.session_factory() as session:
            if repo.kill_engaged(session):
                raise KillSwitchEngaged("Emergency shutdown is engaged.")
            row = repo.add_working_order(
                session,
                symbol=symbol,
                side=side,
                order_type=order_type,
                limit_price=payload.get("limit_price"),
                stop_price=payload.get("stop_price"),
                take_profit=payload.get("take_profit"),
                quantity=payload.get("quantity"),
                reason=str(payload.get("reason", "")),
            )
            repo.add_notification(session, kind="working_order", message=f"Working {side} {symbol} accepted.")
            session.commit()
            return _working_dict(row)

    def list_working(self) -> list[dict]:
        with self.session_factory() as session:
            return [_working_dict(row) for row in repo.list_working_orders(session, status="")]

    def sweep_working(self) -> None:
        prices = self.market.snapshot().get("prices", {})
        with self.session_factory() as session:
            if repo.kill_engaged(session):
                return
            for row in repo.list_working_orders(session):
                price = prices.get(row.symbol)
                trigger = _trigger_price(row, price)
                if trigger is None:
                    continue
                order = OrderRow(
                    symbol=row.symbol,
                    side=row.side,
                    quantity=row.quantity,
                    stop_price=row.stop_price,
                    reference_price=trigger,
                    mode="paper",
                    status="approved",
                    approval_status="approved",
                    reason=row.reason or row.order_type,
                )
                session.add(order)
                session.flush()
                try:
                    self._execute_paper(session, order)
                except TradingError as exc:
                    row.status = "rejected"
                    row.reason = str(exc)
                    continue
                row.status = "filled"
                if row.side == "BUY" and (row.stop_price or row.take_profit):
                    repo.add_working_order(
                        session,
                        symbol=row.symbol,
                        side="SELL",
                        order_type="protection",
                        stop_price=row.stop_price,
                        take_profit=row.take_profit,
                        quantity=order.quantity,
                        reason="Protective exit from a filled limit.",
                    )
            session.commit()

    def reset_paper(self) -> dict:
        today = datetime.now(timezone.utc).date().isoformat()
        with self.session_factory() as session:
            repo.reset_paper(session, self.settings.initial_paper_equity, today)
            session.commit()
            return self._account_view(session)

    def trades(self) -> list[dict]:
        with self.session_factory() as session:
            return [repo.trade_dict(row) for row in repo.list_trades(session)]

    def signals(self) -> list[dict]:
        with self.session_factory() as session:
            return [repo.signal_dict(row) for row in repo.list_signals(session)]

    def performance(self) -> list[dict]:
        with self.session_factory() as session:
            return [
                {
                    "id": row.id,
                    "created_at": row.created_at.isoformat(),
                    "source": row.source,
                    "equity": row.equity,
                    "cash": row.cash,
                    "realized_pnl": row.realized_pnl,
                    "daily_pnl": row.daily_pnl,
                }
                for row in repo.list_performance(session)
            ]

    def risk_status(self) -> dict:
        with self.session_factory() as session:
            account = self._account_view(session)
            breached = self.risk.daily_loss_breached(account["day_start_equity"], account["equity"])
            return {
                "max_risk_per_trade": self.settings.max_risk_per_trade,
                "max_daily_loss": self.settings.max_daily_loss,
                "daily_loss_breached": breached,
                "kill_switch": repo.kill_engaged(session),
                "equity": account["equity"],
                "daily_pnl": account["daily_pnl"],
                "daily_pnl_fraction": account["daily_pnl_fraction"],
            }

    def shutdown(self, confirm: bool, reason: str) -> dict:
        if not confirm:
            raise TradingError("Emergency shutdown requires confirm=true.")
        with self.session_factory() as session:
            payload = repo.set_kill_switch(session, True, reason or "Operator emergency shutdown.")
            session.commit()
        self.metrics["shutdowns"] += 1
        logger.warning("emergency shutdown engaged: %s", reason)
        return payload

    def resume(self, phrase: str) -> dict:
        if phrase != RESUME_PHRASE:
            raise TradingError("Resume requires the phrase RESUME.")
        with self.session_factory() as session:
            payload = repo.set_kill_switch(session, False, "Resumed by operator.")
            session.commit()
        logger.warning("emergency shutdown cleared")
        return payload

    def _frames(self, symbol: str, source: str) -> dict[str, list[Candle]]:
        if source == "synthetic":
            base = synthetic_candles(count=1200, interval="15m", seed=11)
            return {"15m": base, "1h": resample(base, INTERVAL_MS["1h"]), "4h": resample(base, INTERVAL_MS["4h"])}
        if source == "cache":
            frames = {interval: self.market.get(symbol, interval) for interval in self.settings.intervals}
            if any(frames.values()):
                return {key: value for key, value in frames.items() if value}
            raise TradingError("The market cache is empty. Refresh from testnet or use synthetic data.")
        if source == "testnet":
            frames = {}
            for interval in self.settings.intervals:
                frames[interval] = self.client.klines(symbol, interval, limit=300)
            return frames
        raise TradingError("Source must be synthetic, cache, or testnet.")

    def _execute_paper(self, session, order) -> dict:
        state = repo.load_paper(session)
        broker = PaperBroker(state, self.cost, self.risk)
        price = self.market.last_price(order.symbol) or order.reference_price
        if price is None:
            raise TradingError("No market price is available. Pass reference_price or refresh market data.")
        marks = self._marks(state, order.symbol, price)
        now = datetime.now(timezone.utc)
        if order.side == "BUY":
            if self.market.last_refresh is not None:
                age = (now - self.market.last_refresh).total_seconds()
                limit = self.settings.market_poll_seconds * (self.settings.stale_candle_gaps + 2)
                if age > limit:
                    raise TradingError("Market data is stale. New entries are suspended.")
            estimate = order.quantity
            fill_estimate = self.cost.fill_price(price, "BUY")
            if estimate is None:
                if order.stop_price is None:
                    raise RiskLimitBreached("A protective stop below the entry price is required.")
                estimate = self.risk.size_long(
                    state.equity(marks),
                    state.cash,
                    fill_estimate,
                    order.stop_price,
                    self.cost.fee_bps,
                )
            elif order.stop_price is not None:
                self.risk.validate_long(state.equity(marks), fill_estimate, order.stop_price, estimate)
            invested = sum(item.quantity * item.avg_price for item in state.positions.values())
            self.risk.check_new_entry(
                open_symbols=list(state.positions),
                symbol=order.symbol.upper(),
                equity=state.equity(marks),
                invested=invested,
                new_notional=estimate * price,
                consecutive_losses=repo.consecutive_losses(session),
            )
            fill = broker.buy(
                order.symbol,
                price,
                now,
                marks,
                stop=order.stop_price,
                quantity=order.quantity,
                reason=order.reason,
            )
        elif order.side == "SELL":
            fill = broker.sell(order.symbol, price, now, marks, quantity=order.quantity, reason=order.reason)
        else:
            raise TradingError("Side must be BUY or SELL.")
        repo.save_paper(session, broker.state)
        trade_row = repo.add_trade(
            session,
            order_id=order.id,
            symbol=fill.symbol,
            side=fill.side,
            quantity=fill.quantity,
            price=fill.price,
            fee=fill.fee,
            realized_pnl=fill.realized_pnl,
            mode="paper",
            reason=fill.reason,
        )
        repo.add_journal(
            session,
            trade_id=trade_row.id,
            symbol=fill.symbol,
            strategy=order.reason or "manual",
            side=fill.side,
            entry_price=fill.price,
            exit_price=fill.price if fill.side == "SELL" else None,
            stop_loss=order.stop_price,
            take_profit=None,
            quantity=fill.quantity,
            fee=fill.fee,
            realized_pnl=fill.realized_pnl,
            regime="",
            reason=order.reason,
            exit_reason=fill.reason if fill.side == "SELL" else "",
            outcome="win" if fill.realized_pnl > 0 else "loss" if fill.realized_pnl < 0 else "open",
            mode="paper",
        )
        repo.add_notification(session, kind="execution", message=f"Paper {fill.side} {fill.symbol} at {fill.price:.4f}.")
        equity = broker.equity(self._marks(broker.state, order.symbol, price))
        repo.add_performance(
            session,
            source="paper",
            equity=equity,
            cash=broker.state.cash,
            realized_pnl=broker.state.realized_pnl,
            daily_pnl=equity - broker.state.day_start_equity,
            meta_json=json.dumps({"order_id": order.id}),
        )
        order.quantity = fill.quantity
        order.status = "filled"
        order.message = f"Paper fill at {fill.price:.8f}."
        return {"order": repo.order_dict(order), "fill": _fill_dict(fill), "account": self._account_from_state(broker.state, {order.symbol: price})}

    def _execute_testnet(self, session, order) -> dict:
        if not self.settings.binance_api_key or not self.settings.binance_api_secret:
            raise TradingError("Testnet API credentials are not configured.")
        price = self.market.last_price(order.symbol) or order.reference_price
        if order.side == "BUY":
            if price is None or order.stop_price is None:
                raise RiskLimitBreached("A reference price and a protective stop are required.")
            state = repo.load_paper(session)
            equity = state.equity({order.symbol: price})
            if self.risk.daily_loss_breached(state.day_start_equity, equity):
                raise RiskLimitBreached("Daily loss limit is reached. New entries are blocked.")
            quantity = order.quantity
            if quantity is None:
                quantity = self.risk.size_long(equity, state.cash, price, order.stop_price, self.cost.fee_bps)
            else:
                self.risk.validate_long(equity, price, order.stop_price, quantity)
        else:
            quantity = order.quantity
            if quantity is None:
                raise TradingError("A sell quantity is required for testnet orders.")
        response = self.router.route_exchange_order(
            mode="testnet",
            symbol=order.symbol,
            side=order.side,
            quantity=quantity,
            approval_status=order.approval_status,
        )
        executed = float(response.get("executedQty") or quantity)
        quote = float(response.get("cummulativeQuoteQty") or 0.0)
        fill_price = quote / executed if executed else float(price or 0.0)
        repo.add_trade(
            session,
            order_id=order.id,
            symbol=order.symbol,
            side=order.side,
            quantity=executed,
            price=fill_price,
            fee=0.0,
            realized_pnl=0.0,
            mode="testnet",
            reason=order.reason,
        )
        order.quantity = executed
        order.status = "filled"
        order.message = f"Testnet order {response.get('orderId', '')} accepted."
        return {"order": repo.order_dict(order), "exchange": {"orderId": response.get("orderId"), "status": response.get("status")}}

    def _marks(self, state, symbol: str, price: float) -> dict[str, float]:
        marks = {symbol: price}
        for held, position in state.positions.items():
            marks.setdefault(held, self.market.last_price(held) or position.avg_price)
        return marks

    def _account_view(self, session) -> dict:
        state = repo.load_paper(session)
        marks = {}
        for symbol, position in state.positions.items():
            marks[symbol] = self.market.last_price(symbol) or position.avg_price
        return self._account_from_state(state, marks)

    def _account_from_state(self, state, marks: dict[str, float]) -> dict:
        equity = state.equity(marks)
        daily = equity - state.day_start_equity
        fraction = daily / state.day_start_equity if state.day_start_equity else 0.0
        return {
            "cash": state.cash,
            "equity": equity,
            "day_start_equity": state.day_start_equity,
            "day_key": state.day_key,
            "realized_pnl": state.realized_pnl,
            "daily_pnl": daily,
            "daily_pnl_fraction": fraction,
            "positions": [
                {
                    "symbol": position.symbol,
                    "quantity": position.quantity,
                    "avg_price": position.avg_price,
                    "mark": marks.get(position.symbol, position.avg_price),
                }
                for position in state.positions.values()
            ],
        }


def _trigger_price(row, price: float | None) -> float | None:
    if price is None:
        return None
    if row.side == "BUY" and row.order_type == "limit" and row.limit_price is not None and price <= row.limit_price:
        return float(row.limit_price)
    if row.side == "SELL" and row.stop_price is not None and price <= row.stop_price:
        return float(row.stop_price)
    if row.side == "SELL" and row.take_profit is not None and price >= row.take_profit:
        return float(row.take_profit)
    return None


def _working_dict(row) -> dict:
    return {
        "id": row.id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "symbol": row.symbol,
        "side": row.side,
        "order_type": row.order_type,
        "limit_price": row.limit_price,
        "stop_price": row.stop_price,
        "take_profit": row.take_profit,
        "quantity": row.quantity,
        "status": row.status,
        "reason": row.reason,
    }


def _fill_dict(fill) -> dict:
    return {
        "symbol": fill.symbol,
        "side": fill.side,
        "quantity": fill.quantity,
        "price": fill.price,
        "fee": fill.fee,
        "realized_pnl": fill.realized_pnl,
    }
