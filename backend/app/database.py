import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.config import get_settings

SCHEMA_SQL = """
-- 0. Settings: portfolio defaults (single row id = 1)
CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    account_capital_usd REAL NOT NULL DEFAULT 10000.0,
    account_capital_thb REAL NOT NULL DEFAULT 300000.0,
    default_risk_pct REAL NOT NULL DEFAULT 1.0,
    cache_ttl_minutes INTEGER NOT NULL DEFAULT 15,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 1. Watchlist: tracked US stocks & Thai DRs (.BK)
CREATE TABLE IF NOT EXISTS watchlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT UNIQUE NOT NULL,
    market TEXT NOT NULL CHECK(market IN ('US', 'TH')),
    currency TEXT NOT NULL CHECK(currency IN ('USD', 'THB')),
    target_buy REAL,
    notes TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Trading Plans: AI analysis + deterministic sizing snapshot
CREATE TABLE IF NOT EXISTS trading_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    market TEXT NOT NULL DEFAULT 'US' CHECK(market IN ('US', 'TH')),
    currency TEXT NOT NULL DEFAULT 'USD' CHECK(currency IN ('USD', 'THB')),
    timeframe TEXT NOT NULL DEFAULT '1D',
    trend_bias TEXT CHECK(trend_bias IN ('BULLISH', 'BEARISH', 'NEUTRAL')),
    entry_price REAL,
    stop_loss REAL,
    take_profit REAL,
    risk_reward_ratio REAL,
    account_capital REAL,
    risk_pct REAL,
    position_size REAL,
    indicator_snapshot TEXT,
    ai_summary TEXT NOT NULL,
    raw_ai_json TEXT,
    model_name TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. Trading Journal: executed trades (MVP: 1 row = 1 Long trade)
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER REFERENCES trading_plans(id) ON DELETE SET NULL,
    symbol TEXT NOT NULL,
    market TEXT NOT NULL DEFAULT 'US' CHECK(market IN ('US', 'TH')),
    currency TEXT NOT NULL DEFAULT 'USD' CHECK(currency IN ('USD', 'THB')),
    side TEXT NOT NULL DEFAULT 'BUY' CHECK(side IN ('BUY', 'SELL')),
    entry_price REAL NOT NULL,
    exit_price REAL,
    shares REAL NOT NULL,
    stop_loss REAL,
    fees REAL NOT NULL DEFAULT 0.0,
    pnl REAL,
    r_multiple REAL,
    strategy_tag TEXT,
    emotion_tag TEXT,
    notes TEXT,
    exit_reason TEXT,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN', 'CLOSED')),
    opened_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    closed_at TIMESTAMP
);

-- 4. Market Cache: reduces repeated yfinance calls on dashboard refresh
CREATE TABLE IF NOT EXISTS market_cache (
    symbol TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_watchlist_market ON watchlist(market);
CREATE INDEX IF NOT EXISTS idx_plans_symbol ON trading_plans(symbol);
CREATE INDEX IF NOT EXISTS idx_trades_status_currency ON trades(status, currency);
"""


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # FastAPI runs generator dependencies and sync endpoints on AnyIO worker threads;
    # each request still owns its own isolated connection from open to close.
    conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db(db_path: Path | None = None) -> Path:
    """Create tables and seed the default settings row if absent."""
    target = db_path or get_settings().resolved_db_path
    with _connect(target) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.execute(
            """
            INSERT OR IGNORE INTO settings (
                id, account_capital_usd, account_capital_thb,
                default_risk_pct, cache_ttl_minutes
            ) VALUES (1, 10000.0, 300000.0, 1.0, ?);
            """,
            (get_settings().cache_ttl_minutes,),
        )
        conn.commit()
    return target


@contextmanager
def get_db(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Context-managed SQLite connection."""
    target = db_path or get_settings().resolved_db_path
    conn = _connect(target)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def db_session() -> Iterator[sqlite3.Connection]:
    """FastAPI dependency yielding a SQLite connection."""
    with get_db() as conn:
        yield conn
