# Security

## Secrets

API keys, the operator token, the arming token, and the AI key are read from the environment. They are not returned by any API route and they are stripped from log records. `.env` is listed in `.dockerignore` and should stay out of git.

## Operator access

If `OPERATOR_TOKEN` is empty, the API does not require a bearer token. Set it before exposing the process beyond localhost. When it is set, every `/api` route except `/api/health` requires `Authorization: Bearer <token>`.

`POST` routes are limited to `RATE_LIMIT_PER_MINUTE` per client address, counted in memory.

CORS allows the local Vite origin. Do not add a wildcard origin.

## Orders

Every paper and Testnet order goes through approval, the kill switch, and the risk manager. The frontend checks are not the control. Live production hosts are refused inside the exchange client before an HTTP call. See `docs/safety.md`.

Testnet keys should be created at https://testnet.binance.vision and should not have withdrawal permission. This application does not call a withdrawal endpoint.

## Audit

Strategy toggles are written to `audit_log`. Order status changes and fills are stored on `orders`, `trades`, and `journal`.
