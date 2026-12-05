# Verification report

Recorded after the commands below were executed in this workspace. Figures describe those runs only.

## Commands and results

| Check | Result |
| --- | --- |
| `uv run pytest` | 37 passed, 1 deselected (the network test), 1 Starlette/httpx deprecation warning |
| `uv run pytest -m integration` | 1 passed. Public Spot Testnet `ping`, `time`, ticker, and `klines` for BTCUSDT. No order was sent |
| `uv run ruff check backend` | All checks passed. The configured rules are pycodestyle and pyflakes |
| `npm run lint` and `npm run build` in `frontend/` | Typecheck passed. Vite build wrote `frontend/dist` |
| `GET /api/health` on the running API | `status: ok`, `live_trading_sealed: true`, `live_trading_enabled: false` |
| Public Testnet poll | BTC, ETH, BNB, and SOL prices arrived with `last_error: null` |
| Dashboard at `http://127.0.0.1:5174` | Overview showed those prices and the paper book. Signals returned four HOLD proposals in a `strong_bearish` regime. Local AI review stated it cannot send an order. Portfolio showed paper totals and “Testnet API credentials are not configured.” The synthetic backtest returned about −2.47% over 3 trades. That is a sample, not a profit claim |

The Vite process used port 5174 because 5173 was busy when it started. `make web` still asks for 5173.

## Completed

Market data, indicators, regime detection, strategies A–D, local AI review, backtests with walk-forward metrics, paper market orders, resting limit orders and protective stops, portfolio, journal and CSV export, reports, notifications, strategy flags, operator auth when a token is set, rate limiting, kill switch persistence, and a sealed live route.

## Not verified here

- Signed Testnet account or order calls. No Testnet keys are configured, and none were sent.
- A live websocket disconnect and reconnect. Reconnect backoff is unit-tested. The running service polls REST.
- An external LLM. With no provider key, review stays local.
- Docker. No Docker daemon was available, so the image was not built.
- PostgreSQL. The running database is SQLite. The schema avoids SQLite-only types, and the driver is not installed.
- Telegram. Notifications are stored for the dashboard only.

## Known limitations

- Live order routing cannot be turned on with environment flags. Production hosts are refused before any HTTP call.
- Indicator math is NumPy, not the TA-Lib C library.
- Daily and weekly reports leave maximum drawdown empty. Drawdown is computed on backtests, where an equity curve exists.
- Journal rows start with fills created after the journal table was added. Older paper positions remain in the book without a matching journal row.
- A sell journal row stores the exit fill as its entry price. The open position still keeps the original average in the paper book.
- The rate limit is per process and resets on restart.
- Strategy rankings use the journal sample only and do not disable a strategy.
