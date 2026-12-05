# Deployment

## Local macOS

```bash
cp .env.example .env
make install
make api
make web
```

Keep `.env` on the machine. Bind the API to `127.0.0.1` unless `OPERATOR_TOKEN` is set.

## Docker

The workstation used for this build did not have a Docker daemon, so this image was not built or run here.

```bash
cp .env.example .env
docker compose up --build -d
```

Compose publishes the API on `127.0.0.1:8000`, forces `LIVE_TRADING_ENABLED=false`, and stores SQLite on a named volume. `.env` is excluded from the image by `.dockerignore`. When `frontend/dist` is present, FastAPI serves the built desk.

## VPS

Run the API under systemd with `Restart=always`, a dedicated user, and the working directory set to the repository. Example unit:

```ini
[Service]
WorkingDirectory=/opt/binance-spot-platform
EnvironmentFile=/opt/binance-spot-platform/.env
ExecStart=/opt/binance-spot-platform/.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
Restart=always
```

Put a reverse proxy in front if you need TLS. Do not publish port 8000 on a public interface without the operator token and TLS.

## Database

SQLite is the default. A PostgreSQL URL can be set in `DATABASE_URL`. Install a driver such as `psycopg` before using it; it is not in the default dependency set. Create tables with:

```bash
uv run alembic upgrade head
```

The API also calls `create_all` on startup, which adds missing tables without dropping data.

## Backups and logs

Copy `data/trading.db` while the process is stopped, or use `sqlite3 data/trading.db ".backup data/backup.db"`. Logs are structured text on stderr and in `data/app.log`. Health is `GET /api/health`.
