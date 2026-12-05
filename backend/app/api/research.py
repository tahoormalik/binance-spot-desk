"""Research, portfolio, journal, and monitoring routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from app.errors import NotFoundError, TradingError
from app.services.desk import Desk

router = APIRouter(prefix="/api")


class StrategyIn(BaseModel):
    name: str
    enabled: bool


def _desk(request: Request) -> Desk:
    return Desk(request.app.state.platform)


def _call(action):
    try:
        return action()
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TradingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/signals/live")
def live_signals(request: Request, symbol: str = "BTCUSDT", source: str = "synthetic"):
    return _call(lambda: _desk(request).signals(symbol, source))


@router.get("/regime")
def regime(request: Request, symbol: str = "BTCUSDT", source: str = "synthetic"):
    return _call(lambda: _desk(request).regime(symbol, source))


@router.post("/ai/review")
def ai_review(request: Request, symbol: str = "BTCUSDT", source: str = "synthetic"):
    return _call(lambda: _desk(request).ai_review(symbol, source))


@router.get("/market/orderbook")
def order_book(request: Request, symbol: str = "BTCUSDT"):
    return _call(lambda: _desk(request).order_book(symbol))


@router.get("/market/rules")
def rules(request: Request, symbol: str = "BTCUSDT"):
    return _call(lambda: _desk(request).rules(symbol))


@router.get("/exchange/balances")
def balances(request: Request):
    return _desk(request).testnet_balances()


@router.get("/portfolio")
def portfolio(request: Request):
    return _desk(request).portfolio()


@router.get("/journal")
def journal(request: Request, symbol: str = "", strategy: str = "", outcome: str = ""):
    return _desk(request).journal(symbol, strategy, outcome)


@router.get("/journal/export.csv")
def journal_csv(request: Request, symbol: str = "", strategy: str = "", outcome: str = ""):
    content = _desk(request).journal_csv(symbol, strategy, outcome)
    return Response(content, media_type="text/csv", headers={"Content-Disposition": "attachment; filename=journal.csv"})


@router.get("/reports/daily")
def daily(request: Request):
    return _desk(request).report(1)


@router.get("/reports/weekly")
def weekly(request: Request):
    return _desk(request).report(7)


@router.get("/performance/strategies")
def strategy_performance(request: Request):
    return _desk(request).performance()


@router.get("/notifications")
def notifications(request: Request):
    return _desk(request).notifications()


@router.post("/notifications/{notification_id}/read")
def read_notification(request: Request, notification_id: int):
    return _call(lambda: _desk(request).mark_read(notification_id))


@router.get("/strategies")
def strategies(request: Request):
    return _desk(request).strategies()


@router.post("/strategies")
def update_strategy(request: Request, body: StrategyIn):
    return _desk(request).set_strategy(body.name, body.enabled)


@router.get("/monitoring")
def monitoring(request: Request):
    return _desk(request).monitoring()
