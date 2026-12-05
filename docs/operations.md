# Operations

## Start

```bash
make api    # http://127.0.0.1:8000
make web    # http://127.0.0.1:5173
```

`make api` binds to localhost. The process creates `data/trading.db` on startup and seeds the kill switch, the paper balance, and the strategy flags when those rows are missing.

## Health

`GET /api/health` stays open even when `OPERATOR_TOKEN` is set. A degraded database sets `status` to `degraded`. A market-data error is stored on the engine and shown by `GET /api/monitoring`. New paper entries are refused when the last successful poll is older than `MARKET_POLL_SECONDS * (STALE_CANDLE_GAPS + 2)`.

## Shutdown

`POST /api/admin/shutdown` with `{"confirm": true}` persists the kill switch. It survives a process restart. Resume with `POST /api/admin/resume` and the body `{"phrase": "RESUME"}`.

## Backups

Stop the API, then copy the database:

```bash
cp data/trading.db "data/trading-$(date +%Y%m%d).db"
```

For PostgreSQL, use `pg_dump` against `DATABASE_URL`. The schema is SQLAlchemy and does not use SQLite-only column types. The PostgreSQL driver is not installed in the default environment.

## Logs

Logs go to the process stderr and to `data/app.log` when the logging setup creates that directory. API keys, the arming token, the operator token, and the AI key are redacted. Do not raise the log level in a way that prints request query strings from signed Binance calls; the client logs the path and status only.

## Restart

`systemd` or Docker `restart: unless-stopped` can restart the API. The kill switch, paper book, journal, and approvals are in the database, so a restart keeps them. The in-memory rate limit resets.
