from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import ai_planner, market_data
from app.ai_planner import AIPlanOutput, AIRateLimitError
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
    db_file = tmp_path / "test_plans_trades.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client

    get_settings.cache_clear()


def test_generate_plan_requires_gemini_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "nokey.db"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()

    with TestClient(create_app()) as c:
        resp = c.post("/api/plans/generate", json={"symbol": "NVDA", "market": "US"})
        assert resp.status_code == 503

    get_settings.cache_clear()


def test_generate_plan_persists_deterministic_size_and_links_trade(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        market_data,
        "fetch_ohlcv_from_yfinance",
        lambda symbol, period="6mo": _sample_ohlcv(days=60, start=100.0),
    )

    def fake_gemini(*, prompt: str, api_key: str, model_name: str):
        output = AIPlanOutput(
            trend_bias="BULLISH",
            suggested_entry=120.0,
            suggested_stop_loss=115.0,
            suggested_take_profit=135.0,
            summary="ราคาอยู่เหนือ EMA20 และ EMA50 โมเมนตัมเป็นขาขึ้น",
            key_risks=["RSI เริ่มสูง", "ความผันผวนช่วงประกาศงบ"],
            invalidation_condition="ปิดต่ำกว่า 115",
        )
        return output, output.model_dump_json()

    monkeypatch.setattr(ai_planner, "call_gemini_structured", fake_gemini)

    r_plan = client.post(
        "/api/plans/generate",
        json={"symbol": "nvda", "market": "US", "account_capital": 10000, "risk_pct": 1.0},
    )
    assert r_plan.status_code == 201
    plan = r_plan.json()
    assert plan["symbol"] == "NVDA"
    assert plan["currency"] == "USD"
    # Deterministic sizing: 100 / (120 - 115) = 20 shares, R:R = 15 / 5 = 3.0
    assert plan["position_size"] == 20.0
    assert plan["risk_reward_ratio"] == 3.0
    assert plan["indicator_snapshot"]["ema20"] is not None

    # Open a US trade linked to this plan and close as a winner
    r_trade = client.post(
        "/api/trades",
        json={
            "plan_id": plan["id"],
            "symbol": "nvda",
            "market": "US",
            "entry_price": 120.0,
            "shares": 20.0,
            "stop_loss": 115.0,
            "fees": 2.0,
            "emotion_tag": "Plan",
            "strategy_tag": "Pullback",
        },
    )
    assert r_trade.status_code == 201
    trade = r_trade.json()
    assert trade["plan_id"] == plan["id"]
    assert trade["status"] == "OPEN"

    r_close = client.patch(
        f"/api/trades/{trade['id']}/close",
        json={"exit_price": 130.0, "additional_fees": 2.0, "exit_reason": "Partial TP"},
    )
    assert r_close.status_code == 200
    closed = r_close.json()
    assert closed["status"] == "CLOSED"
    # Gross = (130 - 120) * 20 = 200, fees = 4 -> net = 196, R = 196 / 100 = 1.96
    assert closed["pnl"] == 196.0
    assert closed["r_multiple"] == 1.96

    # Double close returns 409
    assert client.patch(f"/api/trades/{trade['id']}/close", json={"exit_price": 131.0}).status_code == 409

    # Open & close a losing Thai DR trade (THB stays separate from USD!)
    r_th = client.post(
        "/api/trades",
        json={
            "symbol": "nvda80",
            "market": "TH",
            "entry_price": 40.0,
            "shares": 500,
            "stop_loss": 38.0,
            "emotion_tag": "FOMO",
        },
    )
    assert r_th.status_code == 201
    th_id = r_th.json()["id"]
    assert r_th.json()["symbol"] == "NVDA80.BK"
    client.patch(f"/api/trades/{th_id}/close", json={"exit_price": 38.0, "exit_reason": "Hit SL"})

    stats = client.get("/api/journal/stats").json()
    assert stats["total_trades"] == 2
    assert stats["closed_trades"] == 2
    assert stats["overall_win_rate_pct"] == 50.0
    assert stats["by_currency"]["USD"]["total_pnl"] == 196.0
    assert stats["by_currency"]["USD"]["win_rate_pct"] == 100.0
    assert stats["by_currency"]["THB"]["total_pnl"] == -1000.0
    assert stats["by_currency"]["THB"]["avg_r"] == -1.0
    assert {e["emotion_tag"] for e in stats["by_emotion"]} == {"Plan", "FOMO"}


def test_generate_plan_handles_rate_limit_429(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        market_data,
        "fetch_ohlcv_from_yfinance",
        lambda symbol, period="6mo": _sample_ohlcv(days=60),
    )

    def raise_429(*, prompt: str, api_key: str, model_name: str):
        raise AIRateLimitError("Quota exceeded")

    monkeypatch.setattr(ai_planner, "call_gemini_structured", raise_429)

    resp = client.post("/api/plans/generate", json={"symbol": "MSFT", "market": "US"})
    assert resp.status_code == 429


def test_generate_plan_handles_invalid_ai_levels_safely(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        market_data,
        "fetch_ohlcv_from_yfinance",
        lambda symbol, period="6mo": _sample_ohlcv(days=60),
    )

    def bad_levels(*, prompt: str, api_key: str, model_name: str):
        # Stop loss above entry violates LONG rule
        output = AIPlanOutput(
            trend_bias="BEARISH",
            suggested_entry=100.0,
            suggested_stop_loss=105.0,
            suggested_take_profit=120.0,
            summary="แนวโน้มอ่อนแอ",
            key_risks=["หลุดแนวรับ"],
            invalidation_condition="ยืนเหนือ 105",
        )
        return output, output.model_dump_json()

    monkeypatch.setattr(ai_planner, "call_gemini_structured", bad_levels)

    resp = client.post("/api/plans/generate", json={"symbol": "TSLA", "market": "US"})
    assert resp.status_code == 201
    data = resp.json()
    assert data["position_size"] is None
    assert data["risk_reward_ratio"] is None
    assert "[Sizing Note]" in data["ai_summary"]
