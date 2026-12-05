# Safety

Live Binance Spot orders are not available in this build.

## What is refused

- `ExecutionRouter` raises before any live HTTP call, including when `LIVE_TRADING_ENABLED=true`, the arming token matches, and the ticket is approved.
- `BinanceSpotClient.place_order` refuses `api.binance.com`, `api1.binance.com`, `api2.binance.com`, `api3.binance.com`, and `api-gcp.binance.com`. Passing `allow_live=True` still refuses. The guard runs before the HTTP client is used.
- `build_client` stays on `https://testnet.binance.vision` when `BINANCE_USE_TESTNET=false`, and logs that mainnet was requested and ignored.
- The desk reports `live_trading_enabled: false` and `live_trading_sealed: true`. There is no control that turns live routing on.

Enabling production trading would be a deliberate code change, reviewed as such, with a separate deployment. Environment variables alone are not that change.

## What can still trade

| Path | Money | Requirements |
| --- | --- | --- |
| Paper | None. Local cash balance. | Approved ticket, kill switch off, risk checks |
| Spot Testnet | Testnet balances, not production funds | Approved ticket, Testnet key pair, kill switch off, risk checks |
| Backtest | None | None. It only reads candles |

Testnet orders are real API calls against Binance’s test environment. This project does not send them during install or tests. The signed client is covered with a mock transport. You have to approve a testnet ticket and provide keys before one is sent.

## Risk controls

- New longs need a stop below the entry.
- Risk at the stop is at most 1% of equity (`MAX_RISK_PER_TRADE`).
- After equity falls 2% from the UTC session baseline (`MAX_DAILY_LOSS`), new buys are blocked. This includes gap losses that are larger than the planned 1%.
- The kill switch blocks paper, testnet, and live routing. Sells do not bypass it. Resume with the exact phrase `RESUME`.
- Secrets from `BINANCE_API_KEY`, `BINANCE_API_SECRET`, and `LIVE_TRADING_ARMING_TOKEN` are stripped from log records.

## Operator drills

1. Submit a ticket with mode `live`, approve it, execute it. The response must say the dispatch is sealed, and the order row must be `blocked`.
2. Engage shutdown, then execute an approved paper ticket. The response must say routing is stopped.
3. Resume with the wrong phrase. It must fail. Resume with `RESUME` and execute again.

## Out of scope

The desk does not authenticate operators. Keep it on localhost or behind a proxy you control. It does not promise the reference strategy makes money. Read the backtest assumptions in `docs/architecture.md` before trusting a number on the screen.
