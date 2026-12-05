"""Database engine and seed rows."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.strategy.library import STRATEGY_NAMES
from app.storage.schema import Base, KillSwitchRow, PaperStateRow, StrategySettingRow


def make_engine(url: str):
    _ensure_sqlite_directory(url)
    connect_args = {}
    kwargs = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        if url in {"sqlite://", "sqlite:///:memory:"} or ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    return create_engine(url, connect_args=connect_args, **kwargs)


def session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def init_db(engine, initial_equity: float) -> None:
    Base.metadata.create_all(engine)
    today = datetime.now(timezone.utc).date().isoformat()
    with Session(engine) as session:
        if session.get(KillSwitchRow, 1) is None:
            session.add(KillSwitchRow(id=1, engaged=False, reason="", updated_at=datetime.now(timezone.utc)))
        if session.get(PaperStateRow, 1) is None:
            session.add(
                PaperStateRow(
                    id=1,
                    cash=initial_equity,
                    day_start_equity=initial_equity,
                    day_key=today,
                    positions_json="{}",
                    realized_pnl=0.0,
                )
            )
        for name in STRATEGY_NAMES:
            if session.get(StrategySettingRow, name) is None:
                session.add(StrategySettingRow(name=name, enabled=True))
        session.commit()


def _ensure_sqlite_directory(url: str) -> None:
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return
    raw = url[len(prefix) :]
    if not raw or raw == ":memory:":
        return
    Path(raw).expanduser().parent.mkdir(parents=True, exist_ok=True)
