# Installation

## Tools

- macOS or Linux
- [uv](https://docs.astral.sh/uv/) (the project installs CPython 3.12 into `.venv`)
- Node.js 22 and npm, for the desk
- Network access to `testnet.binance.vision` if you want live Testnet candles

PostgreSQL and Docker are not required. The default database is a SQLite file at `data/trading.db`.

## Setup

From the repository root:

```bash
cp .env.example .env
uv sync --all-groups
cd frontend && npm install && cd ..
```

Or:

```bash
cp .env.example .env
make install
```

## Run the tests

```bash
uv run pytest
uv run ruff check backend
cd frontend && npm run lint && npm run build
```

That command skips the network test. To check the public Spot Testnet:

```bash
uv run pytest -m integration
uv run python scripts/verify_testnet.py
```

The integration test calls `ping`, `time`, `ticker/price`, and `klines`. It does not send an order.

## Run the desk

Terminal A:

```bash
uv run uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Terminal B:

```bash
cd frontend && npm run dev -- --host 127.0.0.1 --port 5173
```

Open http://127.0.0.1:5173.

Useful first checks:

1. Overview shows equity of 10,000 and “Live sealed”.
2. Market → synthetic loads a candle chart. Testnet loads BTCUSDT from the Spot Testnet.
3. Analysis shows 15m, 1h, and 4h with RSI, MACD, EMA, ATR, and VWAP.
4. Backtest runs a synthetic path and stores the result.
5. Tickets → submit a paper buy, approve it, then execute. The fill includes slippage and a fee.
6. A live-mode ticket stays blocked after approval.
7. Risk → Engage shutdown. The next execute is rejected until you resume with `RESUME`.

## Credentials

Create **Spot Testnet** keys at https://testnet.binance.vision and put them only in `.env`:

```bash
BINANCE_API_KEY=your_testnet_key
BINANCE_API_SECRET=your_testnet_secret
BINANCE_USE_TESTNET=true
```

Do not put production keys in this file. The client will not send them to `api.binance.com`, and logs redact the values, but they should not be on disk here at all.

Without keys, paper trading and public market data still work. Signed Testnet orders return “Testnet API credentials are not configured.”

## Configuration

See `.env.example`. Risk defaults are `MAX_RISK_PER_TRADE=0.01` and `MAX_DAILY_LOSS=0.02`. Fees default to 10 bps and slippage to 5 bps. `MARKET_AUTOSTART=true` polls Testnet every 15 seconds.
