"""HTTP API."""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from app.errors import BinanceError, NotFoundError, TradingError

router = APIRouter(prefix="/api")


class ProposalIn(BaseModel):
    symbol: str = Field(min_length=5, max_length=20)
    side: Literal["BUY", "SELL"]
    quantity: float | None = Field(default=None, gt=0)
    stop_price: float | None = Field(default=None, gt=0)
    reference_price: float | None = Field(default=None, gt=0)
    mode: Literal["paper", "testnet", "live"] = "paper"
    reason: str = ""


class DecisionIn(BaseModel):
    note: str = ""


class ShutdownIn(BaseModel):
    confirm: bool
    reason: str = "Operator emergency shutdown."


class ResumeIn(BaseModel):
    phrase: str


class BacktestIn(BaseModel):
    symbol: str = "BTCUSDT"
    interval: str = "1h"
    source: Literal["synthetic", "testnet"] = "synthetic"
    bars: int = Field(default=300, ge=30, le=1000)
    seed: int = 7
    initial_equity: float = Field(default=10_000, gt=0)
    fee_bps: float = Field(default=10, ge=0)
    slippage_bps: float = Field(default=5, ge=0)


def _platform(request: Request):
    return request.app.state.platform


def _call(action):
    try:
        return action()
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TradingError as exc:
        if isinstance(exc, BinanceError):
            status = 502
        elif exc.__class__.__name__ in {"LiveTradingDisabled", "KillSwitchEngaged", "ApprovalRequired", "RiskLimitBreached"}:
            status = 409
        else:
            status = 400
        raise HTTPException(status_code=status, detail=str(exc)) from exc


@router.get("/health")
def health(request: Request):
    return _platform(request).health()


@router.get("/market/candles")
def candles(request: Request, symbol: str = "BTCUSDT", interval: str = "1h", limit: int = 200, source: str = "synthetic"):
    limit = max(1, min(limit, 1000))
    return _call(lambda: _platform(request).candles(symbol, interval, limit, source))


@router.get("/analysis")
def analysis(request: Request, symbol: str = "BTCUSDT", source: str = "synthetic"):
    return _call(lambda: _platform(request).analysis(symbol, source))


@router.post("/backtests")
def create_backtest(request: Request, body: BacktestIn):
    return _call(
        lambda: _platform(request).run_backtest(
            body.symbol,
            body.interval,
            body.source,
            body.bars,
            body.seed,
            body.initial_equity,
            body.fee_bps,
            body.slippage_bps,
        )
    )


@router.get("/backtests")
def list_backtests(request: Request):
    return _platform(request).list_backtests()


@router.get("/backtests/{backtest_id}")
def get_backtest(request: Request, backtest_id: int):
    return _call(lambda: _platform(request).get_backtest(backtest_id))


@router.get("/paper/account")
def paper_account(request: Request):
    return _platform(request).paper_account()


class ResetIn(BaseModel):
    confirm: bool = False


class WorkingIn(BaseModel):
    symbol: str
    side: str
    order_type: str = "limit"
    limit_price: float | None = None
    stop_price: float | None = None
    take_profit: float | None = None
    quantity: float | None = None
    reason: str = ""


@router.post("/paper/working")
def place_working(request: Request, body: WorkingIn):
    return _call(lambda: _platform(request).place_working(body.model_dump()))


@router.get("/paper/working")
def list_working(request: Request):
    return _platform(request).list_working()


@router.post("/paper/reset")
def reset_paper(request: Request, body: ResetIn):
    if not body.confirm:
        raise HTTPException(status_code=400, detail="Resetting the paper account requires confirm=true.")
    return _platform(request).reset_paper()


@router.post("/orders/proposals")
def propose(request: Request, body: ProposalIn):
    return _call(lambda: _platform(request).propose(body.model_dump()))


@router.get("/orders")
def orders(request: Request):
    return _platform(request).list_orders()


@router.post("/orders/{order_id}/approve")
def approve(request: Request, order_id: int, body: DecisionIn):
    return _call(lambda: _platform(request).decide(order_id, True, body.note))


@router.post("/orders/{order_id}/reject")
def reject(request: Request, order_id: int, body: DecisionIn):
    return _call(lambda: _platform(request).decide(order_id, False, body.note))


@router.post("/orders/{order_id}/execute")
def execute(request: Request, order_id: int):
    token = request.headers.get("X-Arming-Token")
    return _call(lambda: _platform(request).execute(order_id, token))


@router.get("/trades")
def trades(request: Request):
    return _platform(request).trades()


@router.get("/signals")
def signals(request: Request):
    return _platform(request).signals()


@router.get("/performance")
def performance(request: Request):
    return _platform(request).performance()


@router.get("/risk")
def risk(request: Request):
    return _platform(request).risk_status()


@router.post("/admin/shutdown")
def shutdown(request: Request, body: ShutdownIn):
    return _call(lambda: _platform(request).shutdown(body.confirm, body.reason))


@router.post("/admin/resume")
def resume(request: Request, body: ResumeIn):
    return _call(lambda: _platform(request).resume(body.phrase))


@router.websocket("/ws/market")
async def market_socket(websocket: WebSocket):
    await websocket.accept()
    market = websocket.app.state.market
    try:
        while True:
            await websocket.send_json(market.snapshot())
            await asyncio.sleep(2)
    except WebSocketDisconnect:
        return


def install_routes(app: FastAPI) -> None:
    app.include_router(router)
