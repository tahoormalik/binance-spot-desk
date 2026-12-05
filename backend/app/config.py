"""Environment-backed settings. Secrets are read from the environment only."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATABASE = f"sqlite:///{ROOT / 'data' / 'trading.db'}"


class Settings(BaseSettings):
    """Process configuration.

    Live trading flags are recorded for the operator display. They do not
    authorize production orders. See ``app.safety`` and ``app.execution``.
    """

    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    binance_api_key: str = ""
    binance_api_secret: str = ""
    binance_use_testnet: bool = True
    binance_testnet_base_url: str = "https://testnet.binance.vision"
    binance_testnet_ws_url: str = "wss://stream.testnet.binance.vision/ws"
    binance_mainnet_base_url: str = "https://api.binance.com"

    live_trading_enabled: bool = False
    live_trading_arming_token: str = ""

    execution_mode: str = "paper"
    database_url: str = DEFAULT_DATABASE
    initial_paper_equity: float = 10_000.0
    max_risk_per_trade: float = 0.01
    max_daily_loss: float = 0.02
    default_fee_bps: float = 10.0
    default_slippage_bps: float = 5.0
    market_symbols: str = "BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT"
    market_intervals: str = "5m,15m,1h,4h,1d"
    market_poll_seconds: float = 15.0
    market_autostart: bool = True
    max_positions: int = 3
    max_exposure: float = 1.0
    max_consecutive_losses: int = 4
    operator_token: str = ""
    rate_limit_per_minute: int = 120
    ai_provider: str = ""
    ai_model: str = ""
    ai_api_key: str = ""
    ai_base_url: str = ""
    stale_candle_gaps: int = 2
    log_level: str = "INFO"

    @property
    def symbols(self) -> list[str]:
        return [item.strip().upper() for item in self.market_symbols.split(",") if item.strip()]

    @property
    def intervals(self) -> list[str]:
        return [item.strip() for item in self.market_intervals.split(",") if item.strip()]

    @property
    def rest_base_url(self) -> str:
        if self.binance_use_testnet:
            return self.binance_testnet_base_url.rstrip("/")
        return self.binance_mainnet_base_url.rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()
