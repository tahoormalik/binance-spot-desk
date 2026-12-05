"""Manual check for Binance Spot Testnet public data. Does not place orders."""

from app.exchange.client import BinanceSpotClient


def main() -> None:
    client = BinanceSpotClient("https://testnet.binance.vision", timeout=20.0)
    try:
        print("ping", client.ping())
        print("server_time", client.server_time())
        print("btcusdt", client.ticker_price("BTCUSDT"))
        candles = client.klines("BTCUSDT", "1h", limit=2)
        print("klines", len(candles), "last_close", candles[-1].close)
    finally:
        client.close()


if __name__ == "__main__":
    main()
