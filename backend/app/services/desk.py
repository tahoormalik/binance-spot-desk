"""Research, portfolio, journal, and reporting operations."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone

from app.ai.analyst import review
from app.analysis.regime import classify
from app.errors import BinanceError, TradingError
from app.exchange.rules import parse_symbol_rules
from app.market.quality import drop_incomplete
from app.storage import repository as repo
from app.strategy.library import evaluate


class Desk:
    def __init__(self, platform) -> None:
        self.platform = platform

    def signals(self, symbol: str, source: str) -> dict:
        symbol = symbol.upper()
        frames = self._closed_frames(symbol, source)
        trigger = "1h" if "1h" in frames else next(iter(frames))
        higher = frames.get("4h") or frames.get("1d")
        with self.platform.session_factory() as session:
            flags = repo.strategy_flags(session)
        proposals = evaluate(symbol, frames[trigger], higher, flags)
        regime = classify(frames[trigger]).as_dict()
        return {"symbol": symbol, "source": source, "interval": trigger, "regime": regime, "signals": [item.as_dict() for item in proposals]}

    def regime(self, symbol: str, source: str) -> dict:
        payload = self.signals(symbol, source)
        return {"symbol": symbol, "source": source, "regime": payload["regime"]}

    def ai_review(self, symbol: str, source: str) -> dict:
        payload = self.signals(symbol, source)
        from app.strategy.library import StrategySignal

        signals = [
            StrategySignal(
                strategy=item["strategy"],
                symbol=item["symbol"],
                action=item["action"],
                entry=item["entry"],
                stop_loss=item["stop_loss"],
                take_profit=item["take_profit"],
                risk_reward=item["risk_reward"],
                confidence=item["confidence"],
                regime=item["regime"],
                reason=item["reason"],
                timestamp=item["timestamp"],
                indicators=item["indicators"],
            )
            for item in payload["signals"]
        ]
        settings = self.platform.settings
        note = review(
            signals,
            payload["regime"],
            provider=settings.ai_provider,
            model=settings.ai_model,
            api_key=settings.ai_api_key,
            base_url=settings.ai_base_url,
        )
        return {"symbol": symbol, "source": source, "review": note}

    def order_book(self, symbol: str) -> dict:
        try:
            book = self.platform.client.depth(symbol, limit=20)
        except BinanceError as exc:
            raise TradingError(str(exc)) from exc
        return {
            "symbol": symbol.upper(),
            "bids": book.get("bids", [])[:10],
            "asks": book.get("asks", [])[:10],
            "source": "testnet",
        }

    def rules(self, symbol: str) -> dict:
        try:
            info = self.platform.client.exchange_info(symbol)
            parsed = parse_symbol_rules(info)
        except (BinanceError, ValueError) as exc:
            raise TradingError(str(exc)) from exc
        return {
            "symbol": parsed.symbol,
            "min_qty": parsed.min_qty,
            "step_size": parsed.step_size,
            "min_notional": parsed.min_notional,
            "tick_size": parsed.tick_size,
        }

    def testnet_balances(self) -> dict:
        if not self.platform.settings.binance_api_key:
            return {"available": False, "reason": "Testnet API credentials are not configured.", "balances": []}
        try:
            account = self.platform.client.account()
        except BinanceError as exc:
            return {"available": False, "reason": str(exc), "balances": []}
        balances = [
            {"asset": item["asset"], "free": item["free"], "locked": item["locked"]}
            for item in account.get("balances", [])
            if float(item.get("free", 0)) or float(item.get("locked", 0))
        ]
        return {"available": True, "reason": "Binance Spot Testnet balances. These are not the paper account.", "balances": balances}

    def portfolio(self) -> dict:
        account = self.platform.paper_account()
        trades = self.platform.trades()
        now = datetime.now(timezone.utc)
        invested = sum(item["quantity"] * item["avg_price"] for item in account["positions"])
        equity = account["equity"]
        return {
            "label": "paper",
            "starting_balance": self.platform.settings.initial_paper_equity,
            "equity": equity,
            "available_balance": account["cash"],
            "invested_capital": invested,
            "open_positions": account["positions"],
            "realized_pnl": account["realized_pnl"],
            "unrealized_pnl": equity - account["cash"] - invested,
            "daily_pnl": account["daily_pnl"],
            "weekly_pnl": _window_pnl(trades, now - timedelta(days=7)),
            "monthly_pnl": _window_pnl(trades, now - timedelta(days=30)),
            "total_return": (equity - self.platform.settings.initial_paper_equity) / self.platform.settings.initial_paper_equity,
            "exposure": (invested / equity) if equity else 0.0,
            "allocation": _allocation(account["positions"], equity),
            "note": "These figures are the simulated paper book. They are not a Binance account balance.",
        }

    def journal(self, symbol: str = "", strategy: str = "", outcome: str = "") -> list[dict]:
        with self.platform.session_factory() as session:
            return [_journal_dict(row) for row in repo.list_journal(session, symbol, strategy, outcome)]

    def journal_csv(self, symbol: str = "", strategy: str = "", outcome: str = "") -> str:
        rows = self.journal(symbol, strategy, outcome)
        buffer = io.StringIO()
        fields = ["id", "created_at", "symbol", "strategy", "side", "entry_price", "exit_price", "stop_loss", "take_profit", "quantity", "fee", "realized_pnl", "regime", "reason", "exit_reason", "outcome", "mode"]
        writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        return buffer.getvalue()

    def report(self, days: int) -> dict:
        trades = self.platform.trades()
        now = datetime.now(timezone.utc)
        window = _since(trades, now - timedelta(days=days))
        wins = [item for item in window if item["realized_pnl"] > 0]
        losses = [item for item in window if item["realized_pnl"] < 0]
        account = self.platform.paper_account()
        health = self.platform.health()
        net = sum(item["realized_pnl"] for item in window)
        fees = sum(item["fee"] for item in window)
        return {
            "period_days": days,
            "total_trades": len(window),
            "winning_trades": len(wins),
            "losing_trades": len(losses),
            "net_profit": net,
            "fees": fees,
            "win_rate": (len(wins) / len(window)) if window else 0.0,
            "max_drawdown": None,
            "open_positions": account["positions"],
            "risk_warnings": _warnings(account, health),
            "system_health": health["status"],
            "kill_switch": health["kill_switch"],
            "sample_note": "Win rate uses the stored paper fills in this window. It is not a forecast.",
        }

    def performance(self) -> dict:
        rows = self.journal()
        by_strategy: dict[str, dict] = {}
        for row in rows:
            bucket = by_strategy.setdefault(row["strategy"] or "manual", {"trades": 0, "net": 0.0, "wins": 0})
            bucket["trades"] += 1
            bucket["net"] += row["realized_pnl"]
            if row["realized_pnl"] > 0:
                bucket["wins"] += 1
        ranked = sorted(by_strategy.items(), key=lambda item: item[1]["net"], reverse=True)
        return {
            "strategies": [
                {"strategy": name, **stats, "win_rate": (stats["wins"] / stats["trades"]) if stats["trades"] else 0}
                for name, stats in ranked
            ],
            "best": ranked[0][0] if ranked else None,
            "worst": ranked[-1][0] if ranked else None,
            "note": "Rankings use the journal sample only. A small sample does not disable a strategy.",
        }

    def notifications(self) -> list[dict]:
        with self.platform.session_factory() as session:
            return [
                {"id": row.id, "created_at": row.created_at.isoformat(), "kind": row.kind, "message": row.message, "read": row.read}
                for row in repo.list_notifications(session)
            ]

    def mark_read(self, notification_id: int) -> dict:
        with self.platform.session_factory() as session:
            repo.mark_notification(session, notification_id)
            session.commit()
        return {"id": notification_id, "read": True}

    def strategies(self) -> dict[str, bool]:
        with self.platform.session_factory() as session:
            return repo.strategy_flags(session)

    def set_strategy(self, name: str, enabled: bool) -> dict[str, bool]:
        with self.platform.session_factory() as session:
            repo.set_strategy_flag(session, name, enabled)
            repo.add_audit(session, "strategy_toggle", json.dumps({"name": name, "enabled": enabled}))
            session.commit()
            return repo.strategy_flags(session)

    def monitoring(self) -> dict:
        health = self.platform.health()
        market = health["market"]
        return {
            "application": health["status"],
            "database": health["database"],
            "testnet": health["testnet"],
            "live_trading_sealed": True,
            "kill_switch": health["kill_switch"],
            "market_last_refresh": market.get("last_refresh"),
            "market_last_error": market.get("last_error"),
            "credentials_configured": health["credentials_configured"],
            "entries_suspended": bool(health["kill_switch"] or market.get("last_error")),
        }

    def _closed_frames(self, symbol: str, source: str) -> dict:
        frames = self.platform._frames(symbol, source)
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000) if source != "synthetic" else None
        closed = {key: drop_incomplete(value, now_ms) for key, value in frames.items()}
        closed = {key: value for key, value in closed.items() if value}
        if not closed:
            raise TradingError("No completed candles are available.")
        return closed


def _window_pnl(trades: list[dict], start: datetime) -> float:
    return sum(item["realized_pnl"] for item in _since(trades, start))


def _since(trades: list[dict], start: datetime) -> list[dict]:
    chosen = []
    for item in trades:
        created = datetime.fromisoformat(item["created_at"])
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if created >= start:
            chosen.append(item)
    return chosen


def _allocation(positions: list[dict], equity: float) -> list[dict]:
    if equity <= 0:
        return []
    return [
        {"symbol": item["symbol"], "weight": (item["quantity"] * item["mark"]) / equity}
        for item in positions
    ]


def _warnings(account: dict, health: dict) -> list[str]:
    warnings = []
    if health["kill_switch"]:
        warnings.append("Emergency shutdown is engaged.")
    if account["daily_pnl_fraction"] <= -health["risk"]["max_daily_loss"]:
        warnings.append("Daily loss limit is reached.")
    if account["positions"] and len(account["positions"]) >= 3:
        warnings.append("The book is at the maximum simultaneous positions.")
    return warnings


def _journal_dict(row) -> dict:
    return {
        "id": row.id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "trade_id": row.trade_id,
        "symbol": row.symbol,
        "strategy": row.strategy,
        "side": row.side,
        "entry_price": row.entry_price,
        "exit_price": row.exit_price,
        "stop_loss": row.stop_loss,
        "take_profit": row.take_profit,
        "quantity": row.quantity,
        "fee": row.fee,
        "realized_pnl": row.realized_pnl,
        "regime": row.regime,
        "reason": row.reason,
        "exit_reason": row.exit_reason,
        "outcome": row.outcome,
        "mode": row.mode,
    }
