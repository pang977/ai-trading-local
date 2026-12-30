import sqlite3

from fastapi import APIRouter, Depends

from app.database import db_session
from app.schemas import SettingsResponse, SettingsUpdate

router = APIRouter(prefix="/api/settings", tags=["Settings"])


@router.get("", response_model=SettingsResponse)
def read_settings(conn: sqlite3.Connection = Depends(db_session)) -> dict:
    row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
    return dict(row)


@router.put("", response_model=SettingsResponse)
def update_settings(
    payload: SettingsUpdate,
    conn: sqlite3.Connection = Depends(db_session),
) -> dict:
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    if updates:
        allowed_cols = {
            "account_capital_usd",
            "account_capital_thb",
            "default_risk_pct",
            "cache_ttl_minutes",
        }
        fields = [f"{col} = ?" for col in updates if col in allowed_cols]
        values = [updates[col] for col in updates if col in allowed_cols]
        if fields:
            fields.append("updated_at = CURRENT_TIMESTAMP")
            sql = f"UPDATE settings SET {', '.join(fields)} WHERE id = 1"
            conn.execute(sql, values)

    row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
    return dict(row)
