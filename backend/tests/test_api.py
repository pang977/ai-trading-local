from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "test_app.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client

    get_settings.cache_clear()


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database_ok"] is True
    assert body["gemini_configured"] is False


def test_settings_get_and_update(client: TestClient) -> None:
    initial = client.get("/api/settings")
    assert initial.status_code == 200
    assert initial.json()["account_capital_usd"] == 10000.0
    assert initial.json()["account_capital_thb"] == 300000.0

    updated = client.put(
        "/api/settings",
        json={"account_capital_usd": 25000, "default_risk_pct": 1.5},
    )
    assert updated.status_code == 200
    data = updated.json()
    assert data["account_capital_usd"] == 25000.0
    assert data["account_capital_thb"] == 300000.0
    assert data["default_risk_pct"] == 1.5


def test_watchlist_crud_and_th_dr_normalization(client: TestClient) -> None:
    # Create US stock
    r_us = client.post(
        "/api/watchlist",
        json={"symbol": "nvda", "market": "US", "target_buy": 120.5, "notes": "AI leader"},
    )
    assert r_us.status_code == 201
    us_item = r_us.json()
    assert us_item["symbol"] == "NVDA"
    assert us_item["currency"] == "USD"
    assert us_item["is_active"] is True

    # Create Thai DR without .BK suffix -> auto-normalized
    r_th = client.post(
        "/api/watchlist",
        json={"symbol": "nvda80", "market": "TH", "notes": "DR on SET"},
    )
    assert r_th.status_code == 201
    th_item = r_th.json()
    assert th_item["symbol"] == "NVDA80.BK"
    assert th_item["currency"] == "THB"

    # Duplicate returns 409
    r_dup = client.post(
        "/api/watchlist",
        json={"symbol": "NVDA80.BK", "market": "TH"},
    )
    assert r_dup.status_code == 409

    # Filter by market
    only_th = client.get("/api/watchlist?market=TH")
    assert only_th.status_code == 200
    assert [row["symbol"] for row in only_th.json()] == ["NVDA80.BK"]

    # Patch item
    r_patch = client.patch(
        f"/api/watchlist/{us_item['id']}",
        json={"notes": "Wait for pullback", "is_active": False},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["notes"] == "Wait for pullback"
    assert r_patch.json()["is_active"] is False

    # Active-only filter excludes NVDA
    active_list = client.get("/api/watchlist?active_only=true").json()
    assert [row["symbol"] for row in active_list] == ["NVDA80.BK"]

    # Delete item
    r_del = client.delete(f"/api/watchlist/{us_item['id']}")
    assert r_del.status_code == 204
    assert client.get(f"/api/watchlist/{us_item['id']}").status_code == 404


def test_risk_calculate_uses_saved_settings_and_validates(client: TestClient) -> None:
    # Fallback to default THB capital (300,000) & risk (1.0%)
    resp = client.post(
        "/api/risk/calculate",
        json={
            "market": "TH",
            "entry_price": 40.0,
            "stop_loss": 37.0,
            "take_profit": 46.0,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["currency"] == "THB"
    assert data["account_capital"] == 300000.0
    assert data["position_size"] == 1000.0
    assert data["risk_reward_ratio"] == 2.0

    # Invalid stop_loss >= entry_price -> 422
    bad = client.post(
        "/api/risk/calculate",
        json={
            "market": "US",
            "account_capital": 5000,
            "risk_pct": 1.0,
            "entry_price": 100.0,
            "stop_loss": 105.0,
        },
    )
    assert bad.status_code == 422
