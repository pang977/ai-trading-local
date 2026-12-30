from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import market_data
from app.config import get_settings
from app.main import create_app


def _sample_ohlcv(days: int = 60, start: float = 100.0) -> pd.DataFrame:
    dates = pd.date_range("2026-01-01", periods=days, freq="B")
    closes = [start + i * 0.5 for i in range(days)]
    return pd.DataFrame(
        {
            "Open": closes,
            "High": [c + 1.0 for c in closes],
            "Low": [c - 1.0 for c in closes],
            "Close": closes,
            "Volume": [500_000 for _ in closes],
        },
        index=dates,
    )


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "test_market.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client

    get_settings.cache_clear()


def test_market_endpoint_caches_and_refreshes(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_count = 0

    def fake_fetch(symbol: str, period: str = "6mo") -> pd.DataFrame:
        nonlocal call_count
        call_count += 1
        return _sample_ohlcv(days=60, start=100.0 if symbol == "NVDA" else 40.0)

    monkeypatch.setattr(market_data, "fetch_ohlcv_from_yfinance", fake_fetch)

    # First call fetches fresh data
    r1 = client.get("/api/market/nvda?market=US")
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["symbol"] == "NVDA"
    assert body1["currency"] == "USD"
    assert body1["cached"] is False
    assert len(body1["candles"]) == 60
    assert call_count == 1

    # Second call hits SQLite TTL cache (no upstream call)
    r2 = client.get("/api/market/NVDA?market=US")
    assert r2.status_code == 200
    assert r2.json()["cached"] is True
    assert call_count == 1

    # refresh=true bypasses cache
    r3 = client.get("/api/market/NVDA?market=US&refresh=true")
    assert r3.status_code == 200
    assert r3.json()["cached"] is False
    assert call_count == 2

    # Auto-detects Thai DR market when symbol ends with .BK
    r_th = client.get("/api/market/NVDA80.BK")
    assert r_th.status_code == 200
    assert r_th.json()["market"] == "TH"
    assert r_th.json()["currency"] == "THB"


def test_watchlist_validate_ticker_and_include_market(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_fetch(symbol: str, period: str = "6mo") -> pd.DataFrame:
        if symbol == "BADTICKER":
            raise market_data.TickerNotFoundError("No market data found for 'BADTICKER'.")
        return _sample_ohlcv(days=30, start=25.0)

    monkeypatch.setattr(market_data, "fetch_ohlcv_from_yfinance", fake_fetch)

    # Invalid ticker rejected with 400
    r_bad = client.post(
        "/api/watchlist?validate_ticker=true",
        json={"symbol": "BADTICKER", "market": "US"},
    )
    assert r_bad.status_code == 400

    # Valid Thai DR with short history warms cache and flags limited_history
    r_ok = client.post(
        "/api/watchlist?validate_ticker=true",
        json={"symbol": "aapl01", "market": "TH"},
    )
    assert r_ok.status_code == 201
    created = r_ok.json()
    assert created["symbol"] == "AAPL01.BK"
    assert created["market_snapshot"]["limited_history"] is True

    # include_market=true serves snapshot from cache
    r_list = client.get("/api/watchlist?include_market=true")
    assert r_list.status_code == 200
    items = r_list.json()
    assert len(items) == 1
    assert items[0]["market_snapshot"]["cached"] is True
    assert items[0]["market_snapshot"]["currency"] == "THB"
