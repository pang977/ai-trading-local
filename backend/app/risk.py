"""Deterministic risk, position sizing, and PnL calculations.

Kept strictly independent from FastAPI, SQLite, and any LLM logic so every
formula is easy to audit and unit-test.
"""

from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from typing import Literal

Market = Literal["US", "TH"]
Currency = Literal["USD", "THB"]
TradeSide = Literal["BUY", "SELL"]

# US brokers commonly support fractional shares; Thai DRs trade in whole units.
US_SHARE_PRECISION = Decimal("0.0001")


def _floor_to_precision(value: float, market: Market) -> float:
    """Round share count DOWN so actual risk never exceeds the target budget."""
    dec = Decimal(str(value))
    if market == "TH":
        return float(int(dec.to_integral_value(rounding=ROUND_DOWN)))
    return float(dec.quantize(US_SHARE_PRECISION, rounding=ROUND_DOWN))


@dataclass(frozen=True)
class PositionSizingResult:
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


def calculate_position_size(
    *,
    account_capital: float,
    risk_pct: float,
    entry_price: float,
    stop_loss: float,
    take_profit: float | None = None,
    market: Market = "US",
) -> PositionSizingResult:
    """Calculate a safe LONG position size for US stocks or Thai DRs.

    Raises:
        ValueError: If any input violates positive/ordering constraints.
    """
    if market not in ("US", "TH"):
        raise ValueError("market must be 'US' or 'TH'")
    if account_capital <= 0:
        raise ValueError("account_capital must be greater than 0")
    if not (0 < risk_pct <= 100):
        raise ValueError("risk_pct must be between 0 (exclusive) and 100")
    if entry_price <= 0:
        raise ValueError("entry_price must be greater than 0")
    if stop_loss <= 0:
        raise ValueError("stop_loss must be greater than 0")
    if stop_loss >= entry_price:
        raise ValueError("For a LONG position, stop_loss must be strictly below entry_price")
    if take_profit is not None and take_profit <= entry_price:
        raise ValueError("For a LONG position, take_profit must be strictly above entry_price")

    currency: Currency = "THB" if market == "TH" else "USD"
    target_risk_amount = account_capital * (risk_pct / 100.0)
    risk_per_share = entry_price - stop_loss

    raw_size_by_risk = target_risk_amount / risk_per_share
    max_affordable_shares = account_capital / entry_price

    is_capital_limited = raw_size_by_risk > max_affordable_shares
    raw_final_size = min(raw_size_by_risk, max_affordable_shares)
    position_size = _floor_to_precision(raw_final_size, market)

    position_value = position_size * entry_price
    actual_risk_amount = position_size * risk_per_share
    capital_utilization_pct = (position_value / account_capital) * 100.0

    risk_reward_ratio: float | None = None
    potential_profit: float | None = None
    if take_profit is not None:
        reward_per_share = take_profit - entry_price
        risk_reward_ratio = round(reward_per_share / risk_per_share, 2)
        potential_profit = round(position_size * reward_per_share, 2)

    return PositionSizingResult(
        market=market,
        currency=currency,
        account_capital=round(account_capital, 2),
        risk_pct=round(risk_pct, 4),
        entry_price=round(entry_price, 4),
        stop_loss=round(stop_loss, 4),
        take_profit=round(take_profit, 4) if take_profit is not None else None,
        target_risk_amount=round(target_risk_amount, 2),
        risk_per_share=round(risk_per_share, 4),
        position_size=position_size,
        position_value=round(position_value, 2),
        actual_risk_amount=round(actual_risk_amount, 2),
        capital_utilization_pct=round(capital_utilization_pct, 2),
        is_capital_limited=is_capital_limited,
        risk_reward_ratio=risk_reward_ratio,
        potential_profit=potential_profit,
    )


@dataclass(frozen=True)
class TradePnLResult:
    pnl: float
    r_multiple: float | None


def calculate_pnl(
    *,
    entry_price: float,
    exit_price: float,
    shares: float,
    stop_loss: float | None = None,
    fees: float = 0.0,
    side: TradeSide = "BUY",
) -> TradePnLResult:
    """Calculate net PnL and R-multiple for a closed trade."""
    if entry_price <= 0 or exit_price <= 0:
        raise ValueError("entry_price and exit_price must be greater than 0")
    if shares <= 0:
        raise ValueError("shares must be greater than 0")
    if fees < 0:
        raise ValueError("fees cannot be negative")
    if side not in ("BUY", "SELL"):
        raise ValueError("side must be 'BUY' or 'SELL'")

    direction = 1.0 if side == "BUY" else -1.0
    gross_pnl = (exit_price - entry_price) * shares * direction
    net_pnl = gross_pnl - fees

    r_multiple: float | None = None
    if stop_loss is not None:
        risk_per_share = (entry_price - stop_loss) * direction
        if risk_per_share > 0:
            initial_risk = risk_per_share * shares
            r_multiple = round(net_pnl / initial_risk, 2)

    return TradePnLResult(pnl=round(net_pnl, 2), r_multiple=r_multiple)
