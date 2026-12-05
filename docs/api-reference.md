# API reference

Base URL `http://127.0.0.1:8000`. JSON unless noted. When `OPERATOR_TOKEN` is set, send `Authorization: Bearer <token>` on every route except health.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Process, database, kill switch, market cache |
| GET | `/api/market/candles` | `symbol`, `interval`, `limit`, `source` (`testnet`, `cache`, `synthetic`) |
| GET | `/api/market/orderbook` | Public Testnet depth |
| GET | `/api/market/rules` | Lot size, step, and minimum notional |
| GET | `/api/analysis` | Multi-timeframe indicator snapshot |
| GET | `/api/signals/live` | Strategy proposals and regime |
| GET | `/api/regime` | Regime only |
| POST | `/api/ai/review` | Local or provider commentary |
| POST | `/api/backtests` | Run a backtest |
| GET | `/api/backtests` | List stored runs |
| GET | `/api/paper/account` | Simulated balances. Also sweeps resting paper orders |
| POST | `/api/paper/reset` | Requires `{"confirm": true}` |
| POST | `/api/paper/working` | Resting limit buy or protective sell |
| GET | `/api/paper/working` | Resting orders |
| GET | `/api/portfolio` | Paper portfolio totals |
| GET | `/api/exchange/balances` | Testnet balances, or an unavailable reason |
| POST | `/api/orders/proposals` | Create a ticket |
| POST | `/api/orders/{id}/approve` | Approve |
| POST | `/api/orders/{id}/reject` | Reject |
| POST | `/api/orders/{id}/execute` | Fill paper, send Testnet, or refuse live |
| GET | `/api/orders` | Tickets |
| GET | `/api/trades` | Fills |
| GET | `/api/journal` | Filter with `symbol`, `strategy`, `outcome` |
| GET | `/api/journal/export.csv` | CSV download |
| GET | `/api/reports/daily` | One-day paper report |
| GET | `/api/reports/weekly` | Seven-day paper report |
| GET | `/api/performance/strategies` | Journal comparison |
| GET | `/api/notifications` | Desk notifications |
| POST | `/api/notifications/{id}/read` | Mark one read |
| GET | `/api/strategies` | Enable flags |
| POST | `/api/strategies` | `{"name", "enabled"}` |
| GET | `/api/monitoring` | Connectivity and suspension |
| POST | `/api/admin/shutdown` | `{"confirm": true}` |
| POST | `/api/admin/resume` | `{"phrase": "RESUME"}` |
| WS | `/api/ws/market` | Pushes the market snapshot |

Errors use `detail`. Risk, approval, kill-switch, and sealed-live failures return 409. Missing rows return 404. A missing operator token returns 401. Too many POSTs return 429.
