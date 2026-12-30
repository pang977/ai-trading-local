import sqlite3
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.database import db_session
from app.risk import calculate_pnl
from app.schemas import (
    Currency,
    EmotionStats,
    JournalStatsResponse,
    Market,
    TradeCloseRequest,
    TradeCreate,
    TradeResponse,
    TradeStatus,
    normalize_symbol,
)

trades_router = APIRouter(prefix="/api/trades", tags=["Trading Journal"])
stats_router = APIRouter(prefix="/api/journal", tags=["Trading Journal"])


@trades_router.get("", response_model=list[TradeResponse])
def list_trades(
    status_filter: TradeStatus | None = Query(default=None, alias="status"),
    currency: Currency | None = Query(default=None),
    market: Market | None = Query(default=None),
    conn: sqlite3.Connection = Depends(db_session),
) -> list[dict]:
    conditions: list[str] = []
    params: list[object] = []

    if status_filter is not None:
        conditions.append("status = ?")
        params.append(status_filter)
    if currency is not None:
        conditions.append("currency = ?")
        params.append(currency)
    if market is not None:
        conditions.append("market = ?")
        params.append(market)

    sql = "SELECT * FROM trades"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY opened_at DESC, id DESC"

    rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


@trades_router.get("/{trade_id}", response_model=TradeResponse)
def get_trade(
    trade_id: int,
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    row = conn.execute("SELECT * FROM trades WHERE id = ?", (trade_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trade {trade_id} not found",
        )
    return dict(row)


@trades_router.post("", response_model=TradeResponse, status_code=status.HTTP_201_CREATED)
def create_trade(
    payload: TradeCreate,
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    try:
        symbol, currency = normalize_symbol(payload.symbol, payload.market)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    if payload.plan_id is not None:
        plan_exists = conn.execute(
            "SELECT id FROM trading_plans WHERE id = ?",
            (payload.plan_id,),
        ).fetchone()
        if plan_exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Referenced trading plan {payload.plan_id} not found",
            )

    cursor = conn.execute(
        """
        INSERT INTO trades (
            plan_id, symbol, market, currency, side,
            entry_price, shares, stop_loss, fees,
            strategy_tag, emotion_tag, notes, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN')
        """,
        (
            payload.plan_id,
            symbol,
            payload.market,
            currency,
            payload.side,
            payload.entry_price,
            payload.shares,
            payload.stop_loss,
            payload.fees,
            payload.strategy_tag,
            payload.emotion_tag,
            payload.notes,
        ),
    )
    row = conn.execute("SELECT * FROM trades WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return dict(row)


@trades_router.patch("/{trade_id}/close", response_model=TradeResponse)
def close_trade(
    trade_id: int,
    payload: TradeCloseRequest,
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    row = conn.execute("SELECT * FROM trades WHERE id = ?", (trade_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trade {trade_id} not found",
        )
    if row["status"] == "CLOSED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Trade {trade_id} is already closed",
        )

    total_fees = float(row["fees"] or 0.0) + float(payload.additional_fees or 0.0)
    try:
        pnl_result = calculate_pnl(
            entry_price=float(row["entry_price"]),
            exit_price=payload.exit_price,
            shares=float(row["shares"]),
            stop_loss=float(row["stop_loss"]) if row["stop_loss"] is not None else None,
            fees=total_fees,
            side=row["side"],
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    updated_notes = payload.notes if payload.notes is not None else row["notes"]
    conn.execute(
        """
        UPDATE trades
        SET exit_price = ?,
            fees = ?,
            pnl = ?,
            r_multiple = ?,
            exit_reason = ?,
            notes = ?,
            status = 'CLOSED',
            closed_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            payload.exit_price,
            round(total_fees, 2),
            pnl_result.pnl,
            pnl_result.r_multiple,
            payload.exit_reason,
            updated_notes,
            trade_id,
        ),
    )
    updated = conn.execute("SELECT * FROM trades WHERE id = ?", (trade_id,)).fetchone()
    return dict(updated)


@trades_router.delete("/{trade_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_trade(
    trade_id: int,
    conn: sqlite3.Connection = Depends(db_session),
) -> Response:
    cursor = conn.execute("DELETE FROM trades WHERE id = ?", (trade_id,))
    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trade {trade_id} not found",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _compute_currency_bucket(rows: list[sqlite3.Row]) -> dict:
    closed_count = len(rows)
    wins = sum(1 for r in rows if (r["pnl"] or 0.0) > 0)
    losses = sum(1 for r in rows if (r["pnl"] or 0.0) < 0)
    breakeven = closed_count - wins - losses

    total_pnl = round(sum(float(r["pnl"] or 0.0) for r in rows), 2)
    gross_profit = sum(float(r["pnl"]) for r in rows if (r["pnl"] or 0.0) > 0)
    gross_loss = abs(sum(float(r["pnl"]) for r in rows if (r["pnl"] or 0.0) < 0))

    win_rate_pct = round((wins / closed_count) * 100.0, 2) if closed_count > 0 else 0.0
    profit_factor = (
        round(gross_profit / gross_loss, 2)
        if gross_loss > 0
        else (None if gross_profit == 0 else 999.0)
    )

    r_values = [float(r["r_multiple"]) for r in rows if r["r_multiple"] is not None]
    avg_r = round(sum(r_values) / len(r_values), 2) if r_values else None

    return {
        "closed_count": closed_count,
        "wins": wins,
        "losses": losses,
        "breakeven": breakeven,
        "win_rate_pct": win_rate_pct,
        "total_pnl": total_pnl,
        "avg_r": avg_r,
        "profit_factor": profit_factor,
    }


@stats_router.get("/stats", response_model=JournalStatsResponse)
def journal_stats(
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    rows = conn.execute("SELECT * FROM trades").fetchall()
    open_rows = [r for r in rows if r["status"] == "OPEN"]
    closed_rows = [r for r in rows if r["status"] == "CLOSED"]

    overall_wins = sum(1 for r in closed_rows if (r["pnl"] or 0.0) > 0)
    overall_win_rate = (
        round((overall_wins / len(closed_rows)) * 100.0, 2) if closed_rows else 0.0
    )

    by_currency: dict[str, dict] = {}
    for curr in ("USD", "THB"):
        curr_rows = [r for r in closed_rows if r["currency"] == curr]
        by_currency[curr] = _compute_currency_bucket(curr_rows)

    emotion_groups: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for r in closed_rows:
        tag = (r["emotion_tag"] or "Untagged").strip() or "Untagged"
        emotion_groups[tag].append(r)

    by_emotion: list[EmotionStats] = []
    for tag, group in sorted(emotion_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        wins = sum(1 for r in group if (r["pnl"] or 0.0) > 0)
        pnl_usd = round(
            sum(float(r["pnl"] or 0.0) for r in group if r["currency"] == "USD"), 2
        )
        pnl_thb = round(
            sum(float(r["pnl"] or 0.0) for r in group if r["currency"] == "THB"), 2
        )
        by_emotion.append(
            EmotionStats(
                emotion_tag=tag,
                closed_count=len(group),
                wins=wins,
                win_rate_pct=round((wins / len(group)) * 100.0, 2),
                pnl_usd=pnl_usd,
                pnl_thb=pnl_thb,
            )
        )

    return {
        "total_trades": len(rows),
        "open_trades": len(open_rows),
        "closed_trades": len(closed_rows),
        "overall_win_rate_pct": overall_win_rate,
        "by_currency": by_currency,
        "by_emotion": [item.model_dump() for item in by_emotion],
    }
