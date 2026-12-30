import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.database import db_session
from app.market_data import (
    MarketDataError,
    TickerNotFoundError,
    get_market_data_with_cache,
)
from app.schemas import Market, MarketDetailResponse

router = APIRouter(prefix="/api/market", tags=["Market Data"])


@router.get("/{symbol}", response_model=MarketDetailResponse)
def get_market_detail(
    symbol: str,
    market: Market | None = Query(
        default=None,
        description="Optional override. Auto-detects TH when symbol ends with '.BK'.",
    ),
    refresh: bool = Query(
        default=False,
        description="Set true to bypass SQLite TTL cache and fetch fresh data.",
    ),
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    inferred_market: Market = market or ("TH" if symbol.strip().upper().endswith(".BK") else "US")

    try:
        return get_market_data_with_cache(
            conn,
            symbol=symbol,
            market=inferred_market,
            refresh=refresh,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except TickerNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except MarketDataError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
