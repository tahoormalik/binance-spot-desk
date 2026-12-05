# Trading strategies

Signals are computed from completed candles. A strategy returns a proposal. It does not place an order. Each proposal that is a long includes an entry, a stop, a target, a risk/reward ratio, a confidence score, the regime, and a reason. Position size is calculated later by the risk manager as monetary risk divided by the entry-to-stop distance.

Flags live in `strategy_settings` and start enabled. `POST /api/strategies` turns one strategy on or off.

| Name | Idea | When it stays flat |
| --- | --- | --- |
| `ema_trend` | EMA 9 crosses above EMA 21, with EMA 50 above EMA 200 and volume above its average. Stop is 1.5 ATR. Target is 2R. | The cross or the trend filter is absent. |
| `rsi_macd` | MACD histogram crosses above zero, RSI is between 50 and 75, volume confirms, and the higher timeframe is not bearish. | The higher timeframe disagrees or RSI is outside the band. |
| `bollinger_reversion` | Close is at or below the lower band and RSI is below 35. Target is the middle band. | The regime is a strong trend. |
| `breakout` | Close breaks the prior 20-bar high, finishes in the top quarter of the bar, and volume exceeds 1.5 times its average. | The market is a quiet sideways regime. |
| AI review | Ranks the deterministic proposals and lists conflicts. | It never changes size, approval, or the kill switch. |

Uncertain regimes (fewer than 60 completed candles) are not tradable. The engines do not publish a win rate for these rules. A backtest number describes that sample only.
