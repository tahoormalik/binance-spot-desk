# Architecture

The desk is one process boundary with a pure decision core. The React UI talks only to FastAPI. FastAPI talks only to the `Platform` service. The service is the only caller of the paper broker and the execution router.

```text
React desk
    │  /api  and  /api/ws/market
FastAPI
    │
Platform
    ├─ MarketDataEngine ── BinanceSpotClient (Spot Testnet REST)
    ├─ indicators + multi-timeframe narrative
    ├─ ReferenceStrategy
    ├─ Backtest engine (next-open fills, fees, slippage)
    ├─ PaperBroker
    ├─ RiskManager
    └─ ExecutionRouter ── refuses every production order
SQLite
```

## Market data

`MarketDataEngine.refresh_all` polls ticker prices and klines for the configured symbols and intervals. A failed symbol keeps the last good book and records `last_error`. The optional websocket module parses `@kline` events; the poller is the path the service actually runs, because it is easy to test and restart.

Candles used for a decision are closed. The backtest never reads a bar that closes after the decision time (`candles_asof`).

## Indicators

| Indicator | Definition used here |
| --- | --- |
| EMA | SMA seed, then `k = 2 / (period + 1)` |
| RSI | Wilder smoothing. Flat series = 50. No losses = 100 |
| MACD | EMA(12) − EMA(26), signal EMA(9) of the MACD line |
| Bollinger | SMA and population standard deviation, 20 periods, 2 deviations |
| ATR | Wilder smoothing of true range, 14 periods |
| VWAP | Cumulative typical price `(H+L+C)/3` weighted by volume |

The highest timeframe in a set is the regime. Close above a rising EMA(20)/EMA(50) stack is bullish. Anything else is flat for new risk. The trigger timeframe needs RSI above 50, a positive MACD histogram, and price above the fast EMA. The stop is `close − 1.5 × ATR`.

SMA, Stochastic RSI, OBV, and Wilder ADX use the same module. They are NumPy implementations of the published formulas. The optional TA-Lib C library is not required.

The narrative and the AI review are explanations. An external model is called only when `AI_PROVIDER` and `AI_API_KEY` are set. A provider failure returns the local note. Neither path can submit an order.

## Backtest and paper

Both use `CostModel` and `RiskManager`.

- Buy slippage raises the fill. Sell slippage lowers it.
- Fees are basis points of notional, charged on entry and exit.
- Quantity is `equity × 1% / (entry − stop)`, floored to 8 decimals, and also capped by cash.
- A stop on the fill bar exits at the stop, or at the open if the open gaps through it.
- Equity at the UTC day boundary is the daily baseline. A loss of 2% or more blocks new buys. Sells still run unless the kill switch is on.
- Backtests do not look ahead: the signal on bar `i` fills at the open of bar `i + 1`.

## Execution

Every ticket is stored as `pending` until an operator approves or rejects it.

| Mode | Behaviour |
| --- | --- |
| paper | Fills locally against the latest cached price, or `reference_price` when the cache is empty |
| testnet | Signed `POST /api/v3/order` only when Testnet keys exist, the ticket is approved, and risk checks pass |
| live | Authorization checks run, then the router raises. No HTTP order call is made |

`assert_host_allows_order` refuses `api.binance.com` and the other production REST hosts even if `allow_live=True`. `build_client` keeps the shared client on the Testnet host if mainnet is requested.

## Storage

SQLite through SQLAlchemy. `DATABASE_URL` can point at PostgreSQL later because the models use portable types. Tables: `orders`, `trades`, `signals`, `performance`, `backtests`, `risk_events`, `kill_switch`, `paper_state`.

## Shutdown

`POST /api/admin/shutdown` with `confirm: true` sets the kill switch. The next order, in any mode, is rejected before a fill. `POST /api/admin/resume` requires the phrase `RESUME`. Resume does not enable live trading.
