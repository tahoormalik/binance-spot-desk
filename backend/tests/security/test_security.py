from fastapi.testclient import TestClient

from app.bootstrap import create_app
from app.config import Settings


def _client(**overrides) -> TestClient:
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///:memory:",
        market_autostart=False,
        live_trading_enabled=True,
        live_trading_arming_token="arm-token",
        **overrides,
    )
    return TestClient(create_app(settings))


def test_operator_token_blocks_unauthenticated_mutations():
    with _client(operator_token="desk-token") as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/portfolio").status_code == 401
        allowed = client.get("/api/portfolio", headers={"Authorization": "Bearer desk-token"})
        assert allowed.status_code == 200
        assert allowed.json()["label"] == "paper"


def test_rate_limit_and_live_route_stay_closed():
    with _client(rate_limit_per_minute=2) as client:
        body = {"symbol": "BTCUSDT", "side": "BUY", "stop_price": 90, "reference_price": 100, "mode": "live"}
        assert client.post("/api/orders/proposals", json=body).status_code == 200
        assert client.post("/api/orders/proposals", json=body).status_code == 200
        assert client.post("/api/orders/proposals", json=body).status_code == 429
    with _client() as client:
        created = client.post(
            "/api/orders/proposals",
            json={"symbol": "BTCUSDT", "side": "BUY", "quantity": 0.01, "stop_price": 90, "reference_price": 100, "mode": "live"},
        )
        order_id = created.json()["id"]
        client.post(f"/api/orders/{order_id}/approve", json={})
        rejected = client.post(f"/api/orders/{order_id}/execute", headers={"X-Arming-Token": "arm-token"})
        assert rejected.status_code == 409
        assert "disabled" in rejected.json()["detail"].lower() or "sealed" in rejected.json()["detail"].lower()


def test_restart_keeps_the_kill_switch(tmp_path):
    database = f"sqlite:///{tmp_path / 'desk.db'}"
    settings = Settings(_env_file=None, database_url=database, market_autostart=False)
    with TestClient(create_app(settings)) as client:
        assert client.post("/api/admin/shutdown", json={"confirm": True, "reason": "persist"}).status_code == 200
    with TestClient(create_app(settings)) as client:
        health = client.get("/api/health").json()
        assert health["kill_switch"] is True
        assert health["live_trading_sealed"] is True
