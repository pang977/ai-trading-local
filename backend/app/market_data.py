"""Market data fetcher (yfinance), pure pandas indicators, and SQLite TTL cache.

Kept free of FastAPI imports so indicator calculations can be unit-tested
offline with synthetic DataFrames.
"""

from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import pandas as pd

from app.schemas import Currency, Market, normalize_symbol

TrendBias = Literal["BULLISH", "BEARISH", "NEUTRAL"]


class MarketDataError(Exception):
    """Raised when market data cannot be retrieved from upstream."""


class TickerNotFoundError(MarketDataError):
    """Raised when a ticker symbol has no price history on Yahoo Finance."""


def _safe_float(value: Any, decimals: int = 4) -> float | None:
    """Convert numeric values to rounded float, returning None for NaN/inf."""
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return round(num, decimals)


def _flatten_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize DataFrame columns (handles MultiIndex returned by yfinance)."""
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = out.columns.get_level_values(0)
    # Standardize title case (e.g., "close" -> "Close")
    out.columns = [str(col).strip().title() for col in out.columns]
    return out


def compute_indicators(ohlcv: pd.DataFrame) -> pd.DataFrame:
    """Compute EMA20, EMA50, RSI14, MACD(12,26,9), and ATR14 using pure pandas.

    Expects columns: Open, High, Low, Close, Volume (case-insensitive).
    Returns a copy sorted ascending by index with indicator columns appended.
    """
    if ohlcv is None or ohlcv.empty:
        raise TickerNotFoundError("No price history returned for this symbol")

    df = _flatten_columns(ohlcv)
    required = {"Open", "High", "Low", "Close"}
    missing = required - set(df.columns)
    if missing:
        raise MarketDataError(f"OHLCV data is missing columns: {sorted(missing)}")

    if "Volume" not in df.columns:
        df["Volume"] = 0.0

    df = df.sort_index()
    # Drop rows with missing Close prices
    df = df.dropna(subset=["Close"]).copy()
    if df.empty:
        raise TickerNotFoundError("No valid closing prices returned for this symbol")

    close = df["Close"].astype(float)
    high = df["High"].astype(float)
    low = df["Low"].astype(float)

    # EMAs (use min_periods equal to span so short DR histories stay honest as NaN)
    df["EMA20"] = close.ewm(span=20, adjust=False, min_periods=20).mean()
    df["EMA50"] = close.ewm(span=50, adjust=False, min_periods=50).mean()

    # RSI 14 (Wilder smoothing via ewm alpha = 1/14)
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, float("nan"))
    rsi = 100.0 - (100.0 / (1.0 + rs))
    # Pure upward streak -> avg_loss == 0 and avg_gain > 0 => RSI = 100
    rsi = rsi.where(~((avg_loss == 0.0) & (avg_gain > 0.0)), 100.0)
    # Flat price -> both 0 => RSI = 50
    rsi = rsi.where(~((avg_loss == 0.0) & (avg_gain == 0.0)), 50.0)
    df["RSI14"] = rsi

    # MACD (12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False, min_periods=12).mean()
    ema26 = close.ewm(span=26, adjust=False, min_periods=26).mean()
    macd = ema12 - ema26
    macd_signal = macd.ewm(span=9, adjust=False, min_periods=9).mean()
    df["MACD"] = macd
    df["MACD_SIGNAL"] = macd_signal
    df["MACD_HIST"] = macd - macd_signal

    # ATR 14 (Wilder smoothing of True Range)
    prev_close = close.shift(1)
    tr_components = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    )
    true_range = tr_components.max(axis=1)
    df["ATR14"] = true_range.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()

    return df


def determine_trend_bias(
    close: float | None,
    ema20: float | None,
    ema50: float | None,
) -> TrendBias:
    """Classify simple moving-average trend structure."""
    if close is None or ema20 is None or ema50 is None:
        return "NEUTRAL"
    if close > ema20 > ema50:
        return "BULLISH"
    if close < ema20 < ema50:
        return "BEARISH"
    return "NEUTRAL"


def _format_date(idx_val: Any) -> str:
    if hasattr(idx_val, "strftime"):
        return idx_val.strftime("%Y-%m-%d")
    return str(idx_val)[:10]


def build_market_payload(
    *,
    symbol: str,
    market: Market,
    currency: Currency,
    ohlcv: pd.DataFrame,
    period: str = "6mo",
) -> dict[str, Any]:
    """Compute indicators and build a JSON-serializable market payload."""
    df = compute_indicators(ohlcv)
    bars_count = len(df)
    limited_history = bars_count < 50

    latest = df.iloc[-1]
    prev_close = float(df.iloc[-2]["Close"]) if bars_count >= 2 else None
    last_close = _safe_float(latest["Close"], 4)

    change_pct: float | None = None
    if last_close is not None and prev_close not in (None, 0.0):
        change_pct = round(((last_close - prev_close) / prev_close) * 100.0, 2)

    ema20 = _safe_float(latest["EMA20"], 4)
    ema50 = _safe_float(latest["EMA50"], 4)
    rsi14 = _safe_float(latest["RSI14"], 2)
    macd = _safe_float(latest["MACD"], 4)
    macd_signal = _safe_float(latest["MACD_SIGNAL"], 4)
    macd_hist = _safe_float(latest["MACD_HIST"], 4)
    atr14 = _safe_float(latest["ATR14"], 4)
    trend_bias = determine_trend_bias(last_close, ema20, ema50)

    candles: list[dict[str, Any]] = []
    for ts, row in df.iterrows():
        o = _safe_float(row["Open"], 4)
        h = _safe_float(row["High"], 4)
        l_val = _safe_float(row["Low"], 4)
        c = _safe_float(row["Close"], 4)
        if None in (o, h, l_val, c):
            continue
        candles.append(
            {
                "time": _format_date(ts),
                "open": o,
                "high": h,
                "low": l_val,
                "close": c,
                "volume": int(_safe_float(row["Volume"], 0) or 0),
                "ema20": _safe_float(row["EMA20"], 4),
                "ema50": _safe_float(row["EMA50"], 4),
            }
        )

    fetched_at = datetime.now(timezone.utc).isoformat()
    return {
        "symbol": symbol,
        "market": market,
        "currency": currency,
        "period": period,
        "bars_count": bars_count,
        "limited_history": limited_history,
        "last_price": last_close,
        "previous_close": _safe_float(prev_close, 4),
        "change_pct": change_pct,
        "volume": int(_safe_float(latest["Volume"], 0) or 0),
        "trend_bias": trend_bias,
        "indicators": {
            "ema20": ema20,
            "ema50": ema50,
            "rsi14": rsi14,
            "macd": macd,
            "macd_signal": macd_signal,
            "macd_hist": macd_hist,
            "atr14": atr14,
        },
        "candles": candles,
        "fetched_at": fetched_at,
    }


def fetch_ohlcv_from_yfinance(symbol: str, period: str = "6mo") -> pd.DataFrame:
    """Download historical daily OHLCV bars from Yahoo Finance."""
    try:
        import yfinance as yf
    except ImportError as exc:
        raise MarketDataError(
            "yfinance is not installed. Run `pip install -r requirements.txt`."
        ) from exc

    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, interval="1d", auto_adjust=True)
    except Exception as exc:
        raise MarketDataError(
            f"Failed to fetch data for '{symbol}' from Yahoo Finance: {exc}"
        ) from exc

    if df is None or df.empty:
        raise TickerNotFoundError(
            f"No market data found for '{symbol}'. Check the ticker symbol and market."
        )
    return df


def fetch_market_data(symbol: str, market: Market = "US", period: str = "6mo") -> dict[str, Any]:
    """Fetch OHLCV from yfinance and return normalized snapshot + indicators + candles."""
    normalized, currency = normalize_symbol(symbol, market)
    ohlcv = fetch_ohlcv_from_yfinance(normalized, period=period)
    return build_market_payload(
        symbol=normalized,
        market=market,
        currency=currency,
        ohlcv=ohlcv,
        period=period,
    )


def _parse_iso_utc(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_cached_market_data(
    conn: sqlite3.Connection,
    symbol: str,
    ttl_minutes: int,
) -> dict[str, Any] | None:
    """Return cached payload if present and younger than ttl_minutes."""
    row = conn.execute(
        "SELECT payload_json, fetched_at FROM market_cache WHERE symbol = ?",
        (symbol,),
    ).fetchone()
    if row is None:
        return None

    fetched_dt = _parse_iso_utc(str(row["fetched_at"]))
    if fetched_dt is None:
        return None

    if datetime.now(timezone.utc) - fetched_dt > timedelta(minutes=ttl_minutes):
        return None

    try:
        payload = json.loads(row["payload_json"])
    except json.JSONDecodeError:
        return None
    payload["cached"] = True
    return payload


def save_market_cache(
    conn: sqlite3.Connection,
    symbol: str,
    payload: dict[str, Any],
) -> None:
    """Upsert a market payload into SQLite market_cache."""
    fetched_at = payload.get("fetched_at") or datetime.now(timezone.utc).isoformat()
    to_store = {k: v for k, v in payload.items() if k != "cached"}
    conn.execute(
        """
        INSERT INTO market_cache (symbol, payload_json, fetched_at)
        VALUES (?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            payload_json = excluded.payload_json,
            fetched_at = excluded.fetched_at
        """,
        (symbol, json.dumps(to_store), fetched_at),
    )


def get_market_data_with_cache(
    conn: sqlite3.Connection,
    *,
    symbol: str,
    market: Market = "US",
    refresh: bool = False,
    ttl_minutes: int | None = None,
    period: str = "6mo",
) -> dict[str, Any]:
    """Read market data from SQLite TTL cache or fetch fresh data from yfinance."""
    normalized, _currency = normalize_symbol(symbol, market)
    if ttl_minutes is None:
        row = conn.execute("SELECT cache_ttl_minutes FROM settings WHERE id = 1").fetchone()
        ttl_minutes = int(row["cache_ttl_minutes"]) if row else 15

    if not refresh:
        cached = get_cached_market_data(conn, normalized, ttl_minutes)
        if cached is not None:
            return cached

    payload = fetch_market_data(normalized, market=market, period=period)
    save_market_cache(conn, normalized, payload)
    payload["cached"] = False
    return payload
