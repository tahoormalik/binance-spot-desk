# Binance Spot Desk

A local research and execution desk for **Binance Spot**. It polls the Spot **Testnet** for public market data, calculates a multi-timeframe indicator set, backtests with fees and slippage, and routes approved orders to a paper broker.

Production order routing is sealed. Setting environment flags does not place a real Binance order.

This is research software, not a recommendation to trade.

## What it does

- Public Spot Testnet market data (REST), order-book snapshots, and exchange rules
- RSI, MACD, EMA, SMA, Bollinger Bands, ATR, VWAP, Stochastic RSI, ADX, and OBV
- Regime classification and five configurable strategies
- Optional LLM commentary that cannot place or resize orders
- Backtests with fees, slippage, next-bar fills, and walk-forward splits
- Paper trading, including resting limit orders and protective stops
- Operator approval, portfolio limits, a journal, and daily/weekly reports
- Emergency shutdown that blocks every new fill
- SQLite storage and a React dashboard fed by the API

Spot orders are long-only. A sell closes a long. It does not open a short.

## Layout

```text
backend/app/indicators     RSI, MACD, EMA, Bollinger, ATR, VWAP, multi-timeframe view
backend/app/backtest       cost model and event-driven engine
backend/app/risk           1% trade risk and 2% daily loss
backend/app/paper          local broker
backend/app/exchange       Spot REST client and kline parser
backend/app/execution      router; live dispatch always refuses
backend/app/services       application service behind the API
frontend/                  React desk
```

## Quick start

Requirements: [uv](https://docs.astral.sh/uv/) and Node 22. The repo pins Python 3.12. System Python 3.9 is not used.

```bash
cp .env.example .env
make install
make test
make api
```

In another terminal:

```bash
make web
```

Open http://127.0.0.1:5173. The desk proxies `/api` to http://127.0.0.1:8000.

Verify public Testnet data (no keys, no orders):

```bash
make verify-testnet
```

Installation, deployment, and the safety model are in `docs/`.

## Default safety posture

| Control | Default |
| --- | --- |
| REST host | `https://testnet.binance.vision` |
| Execution | paper |
| Live dispatch | sealed in code |
| API keys | environment only, redacted from logs |
| New orders | require an approved ticket |
| Shutdown | blocks paper, testnet, and live routing |

Leave `BINANCE_API_KEY` empty unless you want signed Testnet orders. Public candles, paper trading, and synthetic backtests work without keys.

## Status

Research and paper trading only. No win rate or performance is claimed: any strategy has to show an edge in backtests and paper trading before real money is even considered. 38 automated tests cover indicators, backtesting, risk limits, the exchange client and safety guards.

---

Built by [Tahoor Naveed](https://www.linkedin.com/in/tahoor-naveed-b40b4321a/). Portfolio: https://claude.ai/artifact/AsfXPJMk2cJodhZrGTpDTq
