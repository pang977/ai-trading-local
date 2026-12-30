from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Market = Literal["US", "TH"]
Currency = Literal["USD", "THB"]
TrendBias = Literal["BULLISH", "BEARISH", "NEUTRAL"]
TradeSide = Literal["BUY", "SELL"]
TradeStatus = Literal["OPEN", "CLOSED"]


def normalize_symbol(symbol: str, market: Market) -> tuple[str, Currency]:
    """Normalize ticker format and derive currency from market.

    Examples:
        ("nvda", "US")     -> ("NVDA", "USD")
        ("nvda80", "TH")   -> ("NVDA80.BK", "THB")
        ("aapl01.bk", "TH")-> ("AAPL01.BK", "THB")
    """
    cleaned = symbol.strip().upper()
    if not cleaned:
        raise ValueError("symbol cannot be empty")
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("symbol cannot contain whitespace")

    if market == "TH":
        if not cleaned.endswith(".BK"):
            cleaned = f"{cleaned}.BK"
        return cleaned, "THB"

    return cleaned, "USD"


class HealthResponse(BaseModel):
    status: Literal["ok"]
    app: str
    version: str
    database_ok: bool
    gemini_configured: bool


class SettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = 1
    account_capital_usd: float
    account_capital_thb: float
    default_risk_pct: float
    cache_ttl_minutes: int
    updated_at: datetime | str | None = None


class SettingsUpdate(BaseModel):
    account_capital_usd: float | None = Field(default=None, gt=0)
    account_capital_thb: float | None = Field(default=None, gt=0)
    default_risk_pct: float | None = Field(default=None, gt=0, le=100)
    cache_ttl_minutes: int | None = Field(default=None, ge=1, le=1440)


class WatchlistCreate(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=20)
    market: Market = "US"
    target_buy: float | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("symbol")
    @classmethod
    def strip_symbol(cls, v: str) -> str:
        cleaned = v.strip().upper()
        if not cleaned:
            raise ValueError("symbol cannot be empty")
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("symbol cannot contain whitespace")
        return cleaned


class WatchlistUpdate(BaseModel):
    target_buy: float | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


class IndicatorSnapshot(BaseModel):
    ema20: float | None = None
    ema50: float | None = None
    rsi14: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None
    atr14: float | None = None


class CandlePoint(BaseModel):
    time: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    ema20: float | None = None
    ema50: float | None = None


class MarketSnapshot(BaseModel):
    symbol: str
    market: Market
    currency: Currency
    bars_count: int
    limited_history: bool
    last_price: float | None = None
    previous_close: float | None = None
    change_pct: float | None = None
    volume: int = 0
    trend_bias: TrendBias
    indicators: IndicatorSnapshot
    fetched_at: str
    cached: bool = False


class MarketDetailResponse(MarketSnapshot):
    period: str
    candles: list[CandlePoint]


class WatchlistItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    market: Market
    currency: Currency
    target_buy: float | None = None
    notes: str | None = None
    is_active: bool
    created_at: str
    updated_at: str
    market_snapshot: MarketSnapshot | None = None
    market_error: str | None = None


class RiskCalculateRequest(BaseModel):
    market: Market = "US"
    account_capital: float | None = Field(
        default=None,
        gt=0,
        description="Defaults to saved portfolio capital for the selected market.",
    )
    risk_pct: float | None = Field(
        default=None,
        gt=0,
        le=100,
        description="Defaults to saved default_risk_pct.",
    )
    entry_price: float = Field(..., gt=0)
    stop_loss: float = Field(..., gt=0)
    take_profit: float | None = Field(default=None, gt=0)


class RiskCalculateResponse(BaseModel):
    market: Market
    currency: Currency
    account_capital: float
    risk_pct: float
    entry_price: float
    stop_loss: float
    take_profit: float | None
    target_risk_amount: float
    risk_per_share: float
    position_size: float
    position_value: float
    actual_risk_amount: float
    capital_utilization_pct: float
    is_capital_limited: bool
    risk_reward_ratio: float | None
    potential_profit: float | None


class PlanGenerateRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=20)
    market: Market = "US"
    account_capital: float | None = Field(default=None, gt=0)
    risk_pct: float | None = Field(default=None, gt=0, le=100)
    notes: str | None = Field(default=None, max_length=500)
    refresh_market: bool = False


class TradingPlanResponse(BaseModel):
    id: int
    symbol: str
    market: Market
    currency: Currency
    timeframe: str
    trend_bias: TrendBias | None = None
    entry_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    risk_reward_ratio: float | None = None
    account_capital: float | None = None
    risk_pct: float | None = None
    position_size: float | None = None
    indicator_snapshot: dict | None = None
    ai_summary: str
    raw_ai_json: str | None = None
    model_name: str | None = None
    created_at: str


class TradeCreate(BaseModel):
    plan_id: int | None = None
    symbol: str = Field(..., min_length=1, max_length=20)
    market: Market = "US"
    side: TradeSide = "BUY"
    entry_price: float = Field(..., gt=0)
    shares: float = Field(..., gt=0)
    stop_loss: float | None = Field(default=None, gt=0)
    fees: float = Field(default=0.0, ge=0)
    strategy_tag: str | None = Field(default=None, max_length=60)
    emotion_tag: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=1000)


class TradeCloseRequest(BaseModel):
    exit_price: float = Field(..., gt=0)
    additional_fees: float = Field(default=0.0, ge=0)
    exit_reason: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=1000)


class TradeResponse(BaseModel):
    id: int
    plan_id: int | None = None
    symbol: str
    market: Market
    currency: Currency
    side: TradeSide
    entry_price: float
    exit_price: float | None = None
    shares: float
    stop_loss: float | None = None
    fees: float
    pnl: float | None = None
    r_multiple: float | None = None
    strategy_tag: str | None = None
    emotion_tag: str | None = None
    notes: str | None = None
    exit_reason: str | None = None
    status: TradeStatus
    opened_at: str
    closed_at: str | None = None


class CurrencyStats(BaseModel):
    closed_count: int
    wins: int
    losses: int
    breakeven: int
    win_rate_pct: float
    total_pnl: float
    avg_r: float | None = None
    profit_factor: float | None = None


class EmotionStats(BaseModel):
    emotion_tag: str
    closed_count: int
    wins: int
    win_rate_pct: float
    pnl_usd: float
    pnl_thb: float


class JournalStatsResponse(BaseModel):
    total_trades: int
    open_trades: int
    closed_trades: int
    overall_win_rate_pct: float
    by_currency: dict[Currency, CurrencyStats]
    by_emotion: list[EmotionStats]
