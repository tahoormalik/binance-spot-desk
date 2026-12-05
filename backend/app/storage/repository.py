"""Persistence helpers. Callers own the session transaction."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import PaperState, Position
from app.errors import NotFoundError
from app.storage.schema import (
    AuditRow,
    BacktestRow,
    JournalRow,
    KillSwitchRow,
    NotificationRow,
    OrderRow,
    PaperStateRow,
    PerformanceRow,
    RiskEventRow,
    SignalRow,
    StrategySettingRow,
    TradeRow,
    WorkingOrderRow,
)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def kill_engaged(session: Session) -> bool:
    row = session.get(KillSwitchRow, 1)
    return bool(row and row.engaged)


def set_kill_switch(session: Session, engaged: bool, reason: str) -> dict:
    row = session.get(KillSwitchRow, 1)
    if row is None:
        row = KillSwitchRow(id=1, engaged=engaged, reason=reason)
        session.add(row)
    row.engaged = engaged
    row.reason = reason
    row.updated_at = datetime.now(timezone.utc)
    session.add(RiskEventRow(kind="shutdown" if engaged else "resume", message=reason))
    return {"engaged": row.engaged, "reason": row.reason, "updated_at": _iso(row.updated_at)}


def load_paper(session: Session) -> PaperState:
    row = session.get(PaperStateRow, 1)
    if row is None:
        raise NotFoundError("Paper account is not initialised.")
    raw = json.loads(row.positions_json or "{}")
    positions = {
        symbol: Position(symbol=symbol, quantity=float(payload["quantity"]), avg_price=float(payload["avg_price"]))
        for symbol, payload in raw.items()
    }
    return PaperState(
        cash=row.cash,
        day_start_equity=row.day_start_equity,
        day_key=row.day_key,
        positions=positions,
        realized_pnl=row.realized_pnl,
    )


def save_paper(session: Session, state: PaperState) -> None:
    row = session.get(PaperStateRow, 1)
    if row is None:
        raise NotFoundError("Paper account is not initialised.")
    row.cash = state.cash
    row.day_start_equity = state.day_start_equity
    row.day_key = state.day_key
    row.realized_pnl = state.realized_pnl
    row.positions_json = json.dumps(
        {
            symbol: {"quantity": position.quantity, "avg_price": position.avg_price}
            for symbol, position in state.positions.items()
        }
    )


def reset_paper(session: Session, equity: float, day_key: str) -> None:
    row = session.get(PaperStateRow, 1)
    if row is None:
        raise NotFoundError("Paper account is not initialised.")
    row.cash = equity
    row.day_start_equity = equity
    row.day_key = day_key
    row.positions_json = "{}"
    row.realized_pnl = 0.0
    session.add(RiskEventRow(kind="reset", message="Paper account reset to starting equity."))


def create_order(session: Session, **fields) -> OrderRow:
    row = OrderRow(**fields)
    session.add(row)
    session.flush()
    return row


def get_order(session: Session, order_id: int) -> OrderRow:
    row = session.get(OrderRow, order_id)
    if row is None:
        raise NotFoundError(f"Order {order_id} was not found.")
    return row


def list_orders(session: Session, limit: int = 100) -> list[OrderRow]:
    return list(session.scalars(select(OrderRow).order_by(OrderRow.id.desc()).limit(limit)))


def add_trade(session: Session, **fields) -> TradeRow:
    row = TradeRow(**fields)
    session.add(row)
    session.flush()
    return row


def list_trades(session: Session, limit: int = 100) -> list[TradeRow]:
    return list(session.scalars(select(TradeRow).order_by(TradeRow.id.desc()).limit(limit)))


def add_signal(session: Session, **fields) -> SignalRow:
    row = SignalRow(**fields)
    session.add(row)
    session.flush()
    return row


def list_signals(session: Session, limit: int = 100) -> list[SignalRow]:
    return list(session.scalars(select(SignalRow).order_by(SignalRow.id.desc()).limit(limit)))


def add_performance(session: Session, **fields) -> None:
    session.add(PerformanceRow(**fields))


def list_performance(session: Session, limit: int = 100) -> list[PerformanceRow]:
    return list(session.scalars(select(PerformanceRow).order_by(PerformanceRow.id.desc()).limit(limit)))


def add_backtest(session: Session, **fields) -> BacktestRow:
    row = BacktestRow(**fields)
    session.add(row)
    session.flush()
    return row


def list_backtests(session: Session, limit: int = 20) -> list[BacktestRow]:
    return list(session.scalars(select(BacktestRow).order_by(BacktestRow.id.desc()).limit(limit)))


def get_backtest(session: Session, backtest_id: int) -> BacktestRow:
    row = session.get(BacktestRow, backtest_id)
    if row is None:
        raise NotFoundError(f"Backtest {backtest_id} was not found.")
    return row


def order_dict(row: OrderRow) -> dict:
    return {
        "id": row.id,
        "created_at": _iso(row.created_at),
        "symbol": row.symbol,
        "side": row.side,
        "quantity": row.quantity,
        "stop_price": row.stop_price,
        "reference_price": row.reference_price,
        "mode": row.mode,
        "status": row.status,
        "approval_status": row.approval_status,
        "reason": row.reason,
        "message": row.message,
    }


def trade_dict(row: TradeRow) -> dict:
    return {
        "id": row.id,
        "created_at": _iso(row.created_at),
        "order_id": row.order_id,
        "symbol": row.symbol,
        "side": row.side,
        "quantity": row.quantity,
        "price": row.price,
        "fee": row.fee,
        "realized_pnl": row.realized_pnl,
        "mode": row.mode,
        "reason": row.reason,
    }


def consecutive_losses(session: Session) -> int:
    count = 0
    for row in list_trades(session, limit=50):
        if row.realized_pnl < 0:
            count += 1
        elif row.realized_pnl > 0:
            break
    return count


def add_journal(session: Session, **fields) -> JournalRow:
    row = JournalRow(**fields)
    session.add(row)
    session.flush()
    return row


def list_journal(session: Session, symbol: str = "", strategy: str = "", outcome: str = "") -> list[JournalRow]:
    rows = list(session.scalars(select(JournalRow).order_by(JournalRow.id.desc()).limit(500)))
    if symbol:
        rows = [row for row in rows if row.symbol == symbol.upper()]
    if strategy:
        rows = [row for row in rows if strategy.lower() in row.strategy.lower()]
    if outcome == "win":
        rows = [row for row in rows if row.realized_pnl > 0]
    elif outcome == "loss":
        rows = [row for row in rows if row.realized_pnl < 0]
    return rows


def add_notification(session: Session, kind: str, message: str) -> None:
    session.add(NotificationRow(kind=kind, message=message, read=False))


def list_notifications(session: Session) -> list[NotificationRow]:
    return list(session.scalars(select(NotificationRow).order_by(NotificationRow.id.desc()).limit(100)))


def mark_notification(session: Session, notification_id: int) -> None:
    row = session.get(NotificationRow, notification_id)
    if row is None:
        raise NotFoundError(f"Notification {notification_id} was not found.")
    row.read = True


def add_audit(session: Session, action: str, detail: str) -> None:
    session.add(AuditRow(action=action, detail=detail))


def strategy_flags(session: Session) -> dict[str, bool]:
    rows = list(session.scalars(select(StrategySettingRow)))
    return {row.name: row.enabled for row in rows}


def set_strategy_flag(session: Session, name: str, enabled: bool) -> None:
    row = session.get(StrategySettingRow, name)
    if row is None:
        session.add(StrategySettingRow(name=name, enabled=enabled))
    else:
        row.enabled = enabled


def add_working_order(session: Session, **fields) -> WorkingOrderRow:
    row = WorkingOrderRow(status="open", **fields)
    session.add(row)
    session.flush()
    return row


def list_working_orders(session: Session, status: str = "open") -> list[WorkingOrderRow]:
    statement = select(WorkingOrderRow).order_by(WorkingOrderRow.id.asc())
    if status:
        statement = statement.where(WorkingOrderRow.status == status)
    return list(session.scalars(statement))


def signal_dict(row: SignalRow) -> dict:
    return {
        "id": row.id,
        "created_at": _iso(row.created_at),
        "symbol": row.symbol,
        "action": row.action,
        "regime": row.regime,
        "reason": row.reason,
    }
