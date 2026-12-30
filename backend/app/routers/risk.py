import sqlite3
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, status

from app.database import db_session
from app.risk import calculate_position_size
from app.schemas import RiskCalculateRequest, RiskCalculateResponse

router = APIRouter(prefix="/api/risk", tags=["Risk Calculator"])


@router.post("/calculate", response_model=RiskCalculateResponse)
def calculate_risk(
    payload: RiskCalculateRequest,
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    account_capital = payload.account_capital
    risk_pct = payload.risk_pct

    if account_capital is None or risk_pct is None:
        settings_row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
        if account_capital is None:
            capital_col = (
                "account_capital_thb"
                if payload.market == "TH"
                else "account_capital_usd"
            )
            account_capital = float(settings_row[capital_col])
        if risk_pct is None:
            risk_pct = float(settings_row["default_risk_pct"])

    try:
        result = calculate_position_size(
            account_capital=account_capital,
            risk_pct=risk_pct,
            entry_price=payload.entry_price,
            stop_loss=payload.stop_loss,
            take_profit=payload.take_profit,
            market=payload.market,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return asdict(result)
