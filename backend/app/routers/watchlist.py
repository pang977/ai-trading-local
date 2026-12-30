import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.database import db_session
from app.market_data import (
    MarketDataError,
    TickerNotFoundError,
    get_market_data_with_cache,
)
from app.schemas import (
    Market,
    WatchlistCreate,
    WatchlistItem,
    WatchlistUpdate,
    normalize_symbol,
)

router = APIRouter(prefix="/api/watchlist", tags=["Watchlist"])


def _row_to_item(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["is_active"] = bool(data["is_active"])
    return data


def _to_snapshot(payload: dict) -> dict:
    return {k: v for k, v in payload.items() if k not in ("candles", "period")}


@router.get("", response_model=list[WatchlistItem])
def list_watchlist(
    market: Market | None = Query(default=None),
    active_only: bool = Query(default=False),
    include_market: bool = Query(
        default=False,
        description="Enrich each item with cached/live market snapshot and indicators.",
    ),
    refresh: bool = Query(
        default=False,
        description="When include_market=true, bypass cache and refresh from yfinance.",
    ),
    conn: sqlite3.Connection = Depends(db_session),
) -> list[dict]:
    conditions: list[str] = []
    params: list[object] = []

    if market is not None:
        conditions.append("market = ?")
        params.append(market)
    if active_only:
        conditions.append("is_active = 1")

    sql = "SELECT * FROM watchlist"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY created_at DESC, id DESC"

    rows = conn.execute(sql, params).fetchall()
    items = [_row_to_item(row) for row in rows]

    if include_market:
        for item in items:
            try:
                payload = get_market_data_with_cache(
                    conn,
                    symbol=item["symbol"],
                    market=item["market"],
                    refresh=refresh,
                )
                item["market_snapshot"] = _to_snapshot(payload)
            except MarketDataError as exc:
                item["market_snapshot"] = None
                item["market_error"] = str(exc)

    return items


@router.get("/{item_id}", response_model=WatchlistItem)
def get_watchlist_item(
    item_id: int,
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    row = conn.execute("SELECT * FROM watchlist WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Watchlist item {item_id} not found",
        )
    return _row_to_item(row)


@router.post("", response_model=WatchlistItem, status_code=status.HTTP_201_CREATED)
def create_watchlist_item(
    payload: WatchlistCreate,
    validate_ticker: bool = Query(
        default=False,
        description="Verify ticker exists on Yahoo Finance before saving and warm cache.",
    ),
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    try:
        symbol, currency = normalize_symbol(payload.symbol, payload.market)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    duplicate = conn.execute(
        "SELECT id FROM watchlist WHERE symbol = ?",
        (symbol,),
    ).fetchone()
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Symbol '{symbol}' is already in the watchlist",
        )

    market_snapshot: dict | None = None
    if validate_ticker:
        try:
            fetched = get_market_data_with_cache(
                conn,
                symbol=symbol,
                market=payload.market,
                refresh=False,
            )
            market_snapshot = _to_snapshot(fetched)
        except TickerNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        except MarketDataError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc

    try:
        cursor = conn.execute(
            """
            INSERT INTO watchlist (symbol, market, currency, target_buy, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
            (symbol, payload.market, currency, payload.target_buy, payload.notes),
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Symbol '{symbol}' is already in the watchlist",
        ) from exc

    row = conn.execute(
        "SELECT * FROM watchlist WHERE id = ?",
        (cursor.lastrowid,),
    ).fetchone()
    item = _row_to_item(row)
    item["market_snapshot"] = market_snapshot
    return item


@router.patch("/{item_id}", response_model=WatchlistItem)
def update_watchlist_item(
    item_id: int,
    payload: WatchlistUpdate,
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    existing = conn.execute("SELECT id FROM watchlist WHERE id = ?", (item_id,)).fetchone()
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Watchlist item {item_id} not found",
        )

    updates = payload.model_dump(exclude_unset=True)
    if updates:
        allowed_cols = {"target_buy", "notes", "is_active"}
        fields: list[str] = []
        values: list[object] = []
        for col, val in updates.items():
            if col not in allowed_cols:
                continue
            if col == "is_active" and val is not None:
                val = int(val)
            fields.append(f"{col} = ?")
            values.append(val)
        if fields:
            fields.append("updated_at = CURRENT_TIMESTAMP")
            values.append(item_id)
            sql = f"UPDATE watchlist SET {', '.join(fields)} WHERE id = ?"
            conn.execute(sql, values)

    row = conn.execute("SELECT * FROM watchlist WHERE id = ?", (item_id,)).fetchone()
    return _row_to_item(row)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_watchlist_item(
    item_id: int,
    conn: sqlite3.Connection = Depends(db_session),
) -> Response:
    cursor = conn.execute("DELETE FROM watchlist WHERE id = ?", (item_id,))
    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Watchlist item {item_id} not found",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
