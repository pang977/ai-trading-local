import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.ai_planner import (
    AINotConfiguredError,
    AIPlannerError,
    AIRateLimitError,
    generate_trading_plan,
)
from app.config import get_settings
from app.database import db_session
from app.market_data import (
    MarketDataError,
    TickerNotFoundError,
    get_market_data_with_cache,
)
from app.schemas import Market, PlanGenerateRequest, TradingPlanResponse, normalize_symbol

router = APIRouter(prefix="/api/plans", tags=["AI Trading Plans"])


def _row_to_plan(row: sqlite3.Row) -> dict:
    data = dict(row)
    snap_raw = data.get("indicator_snapshot")
    if isinstance(snap_raw, str) and snap_raw:
        try:
            data["indicator_snapshot"] = json.loads(snap_raw)
        except json.JSONDecodeError:
            data["indicator_snapshot"] = None
    else:
        data["indicator_snapshot"] = None
    return data


@router.post("/generate", response_model=TradingPlanResponse, status_code=status.HTTP_201_CREATED)
def generate_plan(
    payload: PlanGenerateRequest,
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    cfg = get_settings()
    if not cfg.gemini_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GEMINI_API_KEY is not configured. Add it to your .env file to enable AI plans.",
        )

    try:
        symbol, _currency = normalize_symbol(payload.symbol, payload.market)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    settings_row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
    capital_col = "account_capital_thb" if payload.market == "TH" else "account_capital_usd"
    account_capital = (
        payload.account_capital
        if payload.account_capital is not None
        else float(settings_row[capital_col])
    )
    risk_pct = (
        payload.risk_pct
        if payload.risk_pct is not None
        else float(settings_row["default_risk_pct"])
    )

    try:
        market_payload = get_market_data_with_cache(
            conn,
            symbol=symbol,
            market=payload.market,
            refresh=payload.refresh_market,
        )
    except TickerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except MarketDataError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    try:
        plan = generate_trading_plan(
            market_payload=market_payload,
            account_capital=account_capital,
            risk_pct=risk_pct,
            api_key=cfg.gemini_api_key,
            model_name=cfg.gemini_model,
            user_notes=payload.notes,
        )
    except AINotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except AIRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except AIPlannerError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    cursor = conn.execute(
        """
        INSERT INTO trading_plans (
            symbol, market, currency, timeframe, trend_bias,
            entry_price, stop_loss, take_profit, risk_reward_ratio,
            account_capital, risk_pct, position_size,
            indicator_snapshot, ai_summary, raw_ai_json, model_name
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            plan["symbol"],
            plan["market"],
            plan["currency"],
            plan["timeframe"],
            plan["trend_bias"],
            plan["entry_price"],
            plan["stop_loss"],
            plan["take_profit"],
            plan["risk_reward_ratio"],
            plan["account_capital"],
            plan["risk_pct"],
            plan["position_size"],
            plan["indicator_snapshot"],
            plan["ai_summary"],
            plan["raw_ai_json"],
            plan["model_name"],
        ),
    )
    row = conn.execute(
        "SELECT * FROM trading_plans WHERE id = ?",
        (cursor.lastrowid,),
    ).fetchone()
    return _row_to_plan(row)


@router.get("", response_model=list[TradingPlanResponse])
def list_plans(
    symbol: str | None = Query(default=None),
    market: Market | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    conn: sqlite3.Connection = Depends(db_session),
) -> list[dict]:
    conditions: list[str] = []
    params: list[object] = []

    if market is not None:
        conditions.append("market = ?")
        params.append(market)
    if symbol:
        cleaned = symbol.strip().upper()
        if market == "TH" and not cleaned.endswith(".BK"):
            cleaned = f"{cleaned}.BK"
        conditions.append("symbol = ?")
        params.append(cleaned)

    sql = "SELECT * FROM trading_plans"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)

    rows = conn.execute(sql, params).fetchall()
    return [_row_to_plan(row) for row in rows]


@router.get("/{plan_id}", response_model=TradingPlanResponse)
def get_plan(
    plan_id: int,
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    row = conn.execute("SELECT * FROM trading_plans WHERE id = ?", (plan_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trading plan {plan_id} not found",
        )
    return _row_to_plan(row)


@router.delete("/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_plan(
    plan_id: int,
    conn: sqlite3.Connection = Depends(db_session),
) -> Response:
    cursor = conn.execute("DELETE FROM trading_plans WHERE id = ?", (plan_id,))
    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trading plan {plan_id} not found",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
