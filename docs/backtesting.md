# Backtesting

`POST /api/backtests` runs the reference strategy on synthetic candles or on Testnet history. The engine:

- Generates a signal on a closed bar and fills at the next bar's open.
- Charges the configured fee in basis points and applies adverse slippage.
- Sizes the position from the risk fraction and the stop distance.
- Exits at the stop if the bar trades through it. A gap through the stop fills at the open.
- If a bar trades through both the stop and the target, the stop is used.
- Blocks new buys after the daily loss limit. It does not look at future bars (`candles_asof`).

The response includes Sharpe and Sortino ratios from bar equity changes, profit factor, average win and loss, exposure time, a buy-and-hold return, and a 60/20/20 walk-forward split. Ratios are omitted when the sample is too short. The `sample_note` field states that the figures are not a forecast.

The dashboard's sample button uses synthetic seed 4 so the page has trades to inspect. That seed is a demonstration, not a claim that the strategy makes money.
