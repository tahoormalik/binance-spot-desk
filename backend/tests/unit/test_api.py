import pytest
from fastapi.testclient import TestClient

from app.bootstrap import create_app
from app.config import Settings


@pytest.fixture
def client():
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///:memory:",
        market_autostart=False,
        binance_api_key="",
        binance_api_secret="",
        live_trading_enabled=True,
        live_trading_arming_token="arm-token",
        initial_paper_equity=10_000,
    )
    application = create_app(settings)
    with TestClient(application) as test_client:
        yield test_client


def test_health_reports_live_trading_sealed(client: TestClient):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["live_trading_enabled"] is False
    assert body["live_trading_sealed"] is True
    assert body["live_trading_requested"] is True
    assert body["testnet"] is True
    assert body["kill_switch"] is False
    assert body["database"] == "ok"


def test_paper_ticket_requires_approval_then_fills(client: TestClient):
    created = client.post(
        "/api/orders/proposals",
        json={
            "symbol": "BTCUSDT",
            "side": "BUY",
            "stop_price": 90,
            "reference_price": 100,
            "mode": "paper",
            "reason": "desk test",
        },
    )
    assert created.status_code == 200
    order_id = created.json()["id"]
    blocked = client.post(f"/api/orders/{order_id}/execute")
    assert blocked.status_code == 409

    approved = client.post(f"/api/orders/{order_id}/approve", json={"note": "checked"})
    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "approved"

    filled = client.post(f"/api/orders/{order_id}/execute")
    assert filled.status_code == 200
    body = filled.json()
    assert body["fill"]["side"] == "BUY"
    assert body["fill"]["price"] > 100
    assert body["account"]["cash"] < 10_000
    assert client.get("/api/trades").json()[0]["mode"] == "paper"


def test_live_ticket_is_blocked_and_shutdown_halts_routing(client: TestClient):
    created = client.post(
        "/api/orders/proposals",
        json={
            "symbol": "BTCUSDT",
            "side": "BUY",
            "quantity": 0.01,
            "stop_price": 90,
            "reference_price": 100,
            "mode": "live",
        },
    )
    order_id = created.json()["id"]
    client.post(f"/api/orders/{order_id}/approve", json={})
    rejected = client.post(
        f"/api/orders/{order_id}/execute",
        headers={"X-Arming-Token": "arm-token"},
    )
    assert rejected.status_code == 409
    assert "sealed" in rejected.json()["detail"]

    paper = client.post(
        "/api/orders/proposals",
        json={"symbol": "ETHUSDT", "side": "BUY", "stop_price": 90, "reference_price": 100, "mode": "paper"},
    )
    paper_id = paper.json()["id"]
    client.post(f"/api/orders/{paper_id}/approve", json={})
    assert client.post("/api/admin/shutdown", json={"confirm": False}).status_code == 400
    assert client.post("/api/admin/shutdown", json={"confirm": True, "reason": "drill"}).status_code == 200
    halted = client.post(f"/api/orders/{paper_id}/execute")
    assert halted.status_code == 409
    assert "shutdown" in halted.json()["detail"].lower()
    assert client.post("/api/admin/resume", json={"phrase": "no"}).status_code == 400
    assert client.post("/api/admin/resume", json={"phrase": "RESUME"}).status_code == 200
    assert client.post(f"/api/orders/{paper_id}/execute").status_code == 200


def test_oversized_risk_is_rejected(client: TestClient):
    created = client.post(
        "/api/orders/proposals",
        json={
            "symbol": "BTCUSDT",
            "side": "BUY",
            "quantity": 200,
            "stop_price": 99,
            "reference_price": 100,
            "mode": "paper",
        },
    )
    order_id = created.json()["id"]
    client.post(f"/api/orders/{order_id}/approve", json={})
    response = client.post(f"/api/orders/{order_id}/execute")
    assert response.status_code == 409
    assert "risk" in response.json()["detail"].lower()


def test_synthetic_analysis_and_backtest(client: TestClient):
    analysis = client.get("/api/analysis", params={"symbol": "BTCUSDT", "source": "synthetic"})
    assert analysis.status_code == 200
    body = analysis.json()
    assert body["regime"] in {"bullish", "bearish", "neutral"}
    assert {row["interval"] for row in body["snapshots"]} == {"15m", "1h", "4h"}
    assert body["narrative"]

    backtest = client.post(
        "/api/backtests",
        json={"symbol": "BTCUSDT", "interval": "1h", "source": "synthetic", "bars": 180, "seed": 3},
    )
    assert backtest.status_code == 200
    summary = backtest.json()
    assert summary["initial_equity"] == 10_000
    assert "ending_equity" in summary
    assert summary["fees_paid"] >= 0
    stored = client.get(f"/api/backtests/{summary['id']}")
    assert stored.status_code == 200
    assert stored.json()["trade_count"] == summary["trade_count"]


def test_market_socket_emits_a_snapshot(client: TestClient):
    with client.websocket_connect("/api/ws/market") as socket:
        payload = socket.receive_json()
    assert "prices" in payload
    assert "last_error" in payload
