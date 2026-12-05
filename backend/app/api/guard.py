"""Operator authentication and a small in-memory rate limit.

Health stays open so a process probe does not need the operator token.
Authentication is required for other /api routes only when OPERATOR_TOKEN is set.
"""

from __future__ import annotations

import time

from fastapi import FastAPI
from fastapi.responses import JSONResponse


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str, limit: int) -> bool:
        if limit <= 0:
            return True
        now = time.monotonic()
        recent = [stamp for stamp in self._hits.get(key, []) if now - stamp < 60]
        if len(recent) >= limit:
            self._hits[key] = recent
            return False
        recent.append(now)
        self._hits[key] = recent
        return True


def install_guards(app: FastAPI) -> None:
    limiter = RateLimiter()
    app.state.rate_limiter = limiter

    @app.middleware("http")
    async def guard(request, call_next):
        path = request.url.path
        if not path.startswith("/api"):
            return await call_next(request)
        settings = request.app.state.settings
        if settings.operator_token and path != "/api/health":
            header = request.headers.get("authorization", "")
            if header != f"Bearer {settings.operator_token}":
                return JSONResponse({"detail": "Operator authentication is required."}, status_code=401)
        if request.method == "POST" and not limiter.allow(request.client.host if request.client else "local", settings.rate_limit_per_minute):
            return JSONResponse({"detail": "Rate limit exceeded."}, status_code=429)
        return await call_next(request)
