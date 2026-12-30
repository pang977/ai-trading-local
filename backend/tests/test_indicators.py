import pandas as pd
import pytest

from app.market_data import (
    TickerNotFoundError,
    build_market_payload,
    compute_indicators,
    determine_trend_bias,
)


def _make_ohlcv(closes: list[float], spread: float = 1.0) -> pd.DataFrame:
    dates = pd.date_range("2026-01-01", periods=len(closes), freq="B")
    return pd.DataFrame(
        {
            "Open": [c - 0.2 for c in closes],
            "High": [c + spread for c in closes],
            "Low": [c - spread for c in closes],
            "Close": closes,
            "Volume": [100_000 for _ in closes],
        },
        index=dates,
    )


def test_uptrend_indicators_and_bullish_bias() -> None:
    closes = [100.0 + i * 1.2 for i in range(80)]
    df = _make_ohlcv(closes, spread=1.5)

    payload = build_market_payload(symbol="NVDA", market="US", currency="USD", ohlcv=df)

    assert payload["bars_count"] == 80
    assert payload["limited_history"] is False
    assert payload["trend_bias"] == "BULLISH"
    assert payload["last_price"] == closes[-1]
    assert payload["change_pct"] is not None and payload["change_pct"] > 0

    ind = payload["indicators"]
    assert ind["ema20"] is not None
    assert ind["ema50"] is not None
    assert ind["ema20"] > ind["ema50"]
    # Pure steady uptrend -> RSI hits 100
    assert ind["rsi14"] == 100.0
    assert ind["macd"] is not None and ind["macd"] > 0
    assert ind["atr14"] is not None and ind["atr14"] > 0

    assert len(payload["candles"]) == 80
    assert set(payload["candles"][-1].keys()) == {
        "time",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "ema20",
        "ema50",
    }


def test_downtrend_bias_and_low_rsi() -> None:
    closes = [200.0 - i * 1.0 for i in range(80)]
    payload = build_market_payload(
        symbol="DEMO",
        market="US",
        currency="USD",
        ohlcv=_make_ohlcv(closes),
    )
    assert payload["trend_bias"] == "BEARISH"
    assert payload["indicators"]["rsi14"] == 0.0
    assert payload["indicators"]["macd"] < 0


def test_flat_prices_rsi_is_50_and_neutral() -> None:
    closes = [50.0] * 60
    payload = build_market_payload(
        symbol="FLAT",
        market="US",
        currency="USD",
        ohlcv=_make_ohlcv(closes, spread=0.5),
    )
    assert payload["trend_bias"] == "NEUTRAL"
    assert payload["indicators"]["rsi14"] == 50.0


def test_short_dr_history_sets_limited_history_flag() -> None:
    closes = [30.0 + i * 0.1 for i in range(25)]
    payload = build_market_payload(
        symbol="NEWDR80.BK",
        market="TH",
        currency="THB",
        ohlcv=_make_ohlcv(closes, spread=0.3),
    )
    assert payload["limited_history"] is True
    assert payload["bars_count"] == 25
    assert payload["indicators"]["ema20"] is not None
    assert payload["indicators"]["ema50"] is None
    assert payload["trend_bias"] == "NEUTRAL"


def test_multiindex_columns_from_yfinance_are_flattened() -> None:
    base = _make_ohlcv([100.0 + i for i in range(60)])
    base.columns = pd.MultiIndex.from_product([base.columns, ["NVDA"]])

    result = compute_indicators(base)
    assert "EMA20" in result.columns
    assert "RSI14" in result.columns
    assert pd.notna(result.iloc[-1]["EMA50"])


def test_empty_dataframe_raises_not_found() -> None:
    with pytest.raises(TickerNotFoundError):
        compute_indicators(pd.DataFrame())


def test_determine_trend_bias_handles_missing_values() -> None:
    assert determine_trend_bias(100, None, 95) == "NEUTRAL"
    assert determine_trend_bias(105, 102, 98) == "BULLISH"
    assert determine_trend_bias(90, 95, 100) == "BEARISH"
    assert determine_trend_bias(100, 102, 98) == "NEUTRAL"
