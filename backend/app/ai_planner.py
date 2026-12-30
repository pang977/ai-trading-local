"""Gemini AI trading plan generator using structured JSON output.

Important design principle:
    Gemini provides contextual reasoning, trend bias, suggested price levels,
    risks, and invalidation criteria. All position sizing and Risk/Reward math
    is executed deterministically in `app.risk`.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from app.risk import calculate_position_size
from app.schemas import Currency, Market, TrendBias


class AIPlannerError(Exception):
    """Base error for AI planner failures."""


class AINotConfiguredError(AIPlannerError):
    """Raised when GEMINI_API_KEY is missing."""


class AIRateLimitError(AIPlannerError):
    """Raised when Gemini API returns a quota / rate limit error (HTTP 429)."""


class AIPlanOutput(BaseModel):
    """Structured JSON schema enforced on Gemini responses."""

    trend_bias: TrendBias
    suggested_entry: float = Field(..., gt=0, description="Proposed LONG entry price.")
    suggested_stop_loss: float = Field(..., gt=0, description="Proposed stop-loss price below entry.")
    suggested_take_profit: float = Field(..., gt=0, description="Proposed take-profit price above entry.")
    summary: str = Field(..., description="Concise Thai/English thesis explaining the setup in 2–4 sentences.")
    key_risks: list[str] = Field(default_factory=list, description="2–3 main risks to watch.")
    invalidation_condition: str = Field(..., description="Clear price or indicator condition that invalidates the setup.")


def build_plan_prompt(
    *,
    market_payload: dict[str, Any],
    account_capital: float,
    risk_pct: float,
    user_notes: str | None = None,
) -> str:
    """Create a grounded prompt containing technical indicators and context."""
    symbol = market_payload["symbol"]
    market: Market = market_payload["market"]
    currency: Currency = market_payload["currency"]
    ind = market_payload.get("indicators", {})
    limited_note = (
        "NOTE: This ticker has fewer than 50 trading days of history; EMA50 is unavailable. Be extra conservative."
        if market_payload.get("limited_history")
        else "History covers 50+ trading days."
    )
    market_label = "Thai DR (SET, .BK)" if market == "TH" else "US Equity/ETF"
    notes_block = user_notes.strip() if user_notes and user_notes.strip() else "None"

    return (
        "You are a disciplined swing-trading research assistant. "
        "Analyze the technical snapshot below and propose a structured LONG trading plan "
        "for educational journaling only (never claim guaranteed returns).\n\n"
        f"Ticker: {symbol} ({market_label})\n"
        f"Currency: {currency}\n"
        f"Last Price: {market_payload.get('last_price')}\n"
        f"1D Change (%): {market_payload.get('change_pct')}\n"
        f"Observed Trend Bias: {market_payload.get('trend_bias')}\n"
        f"Bars Available: {market_payload.get('bars_count')} — {limited_note}\n\n"
        "Technical Indicators (Daily):\n"
        f"- EMA20: {ind.get('ema20')}\n"
        f"- EMA50: {ind.get('ema50')}\n"
        f"- RSI14: {ind.get('rsi14')}\n"
        f"- MACD: {ind.get('macd')} (Signal: {ind.get('macd_signal')}, Hist: {ind.get('macd_hist')})\n"
        f"- ATR14: {ind.get('atr14')}\n\n"
        "Risk Profile:\n"
        f"- Account Capital: {account_capital} {currency}\n"
        f"- Max Risk Per Trade: {risk_pct}%\n"
        f"- Trader Notes: {notes_block}\n\n"
        "Rules:\n"
        "1. Do NOT calculate position size yourself; Python will compute it deterministically.\n"
        "2. For a LONG setup, suggested_stop_loss MUST be strictly below suggested_entry, "
        "and suggested_take_profit MUST be strictly above suggested_entry.\n"
        "3. Base stop-loss distance reasonably on ATR14 or key moving averages.\n"
        "4. Write summary, key_risks, and invalidation_condition concisely in Thai "
        "(using standard English trading terms where helpful).\n"
    )


def call_gemini_structured(
    *,
    prompt: str,
    api_key: str,
    model_name: str,
) -> tuple[AIPlanOutput, str]:
    """Call Gemini using the google-genai SDK with structured output."""
    if not api_key or not api_key.strip():
        raise AINotConfiguredError(
            "GEMINI_API_KEY is not configured. Add it to your .env file to generate AI plans."
        )

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise AIPlannerError(
            "google-genai is not installed. Run `pip install -r requirements.txt`."
        ) from exc

    try:
        client = genai.Client(api_key=api_key.strip())
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=AIPlanOutput,
                temperature=0.2,
            ),
        )
    except Exception as exc:
        msg = str(exc)
        if "429" in msg or "RESOURCE_EXHAUSTED" in msg.upper() or "QUOTA" in msg.upper():
            raise AIRateLimitError(
                "Gemini API rate limit / free-tier quota exceeded. Please wait and try again."
            ) from exc
        raise AIPlannerError(f"Gemini API call failed: {msg}") from exc

    raw_text = (getattr(response, "text", None) or "").strip()
    if not raw_text:
        raise AIPlannerError("Gemini returned an empty response.")

    try:
        parsed = AIPlanOutput.model_validate_json(raw_text)
    except Exception as exc:
        raise AIPlannerError(f"Gemini returned invalid structured JSON: {exc}") from exc

    return parsed, raw_text


def format_ai_summary(ai_output: AIPlanOutput, sizing_warning: str | None = None) -> str:
    """Format AI structured fields into readable markdown-style text for storage/display."""
    lines = [ai_output.summary.strip()]
    if ai_output.key_risks:
        lines.append("\nKey Risks:")
        for risk in ai_output.key_risks:
            lines.append(f"- {risk.strip()}")
    lines.append(f"\nInvalidation: {ai_output.invalidation_condition.strip()}")
    if sizing_warning:
        lines.append(f"\n[Sizing Note] {sizing_warning}")
    return "\n".join(lines)


def generate_trading_plan(
    *,
    market_payload: dict[str, Any],
    account_capital: float,
    risk_pct: float,
    api_key: str,
    model_name: str = "gemini-2.5-flash",
    user_notes: str | None = None,
) -> dict[str, Any]:
    """Orchestrate prompt building, Gemini call, and deterministic position sizing."""
    prompt = build_plan_prompt(
        market_payload=market_payload,
        account_capital=account_capital,
        risk_pct=risk_pct,
        user_notes=user_notes,
    )
    ai_output, raw_json = call_gemini_structured(
        prompt=prompt,
        api_key=api_key,
        model_name=model_name,
    )

    market: Market = market_payload["market"]
    currency: Currency = market_payload["currency"]
    position_size: float | None = None
    risk_reward_ratio: float | None = None
    sizing_warning: str | None = None

    try:
        sizing = calculate_position_size(
            account_capital=account_capital,
            risk_pct=risk_pct,
            entry_price=ai_output.suggested_entry,
            stop_loss=ai_output.suggested_stop_loss,
            take_profit=ai_output.suggested_take_profit,
            market=market,
        )
        position_size = sizing.position_size
        risk_reward_ratio = sizing.risk_reward_ratio
    except ValueError as exc:
        sizing_warning = (
            f"AI proposed levels failed deterministic LONG validation ({exc}). "
            "Please adjust Entry/SL/TP in the Risk Calculator before entering."
        )

    indicator_snapshot = {
        "last_price": market_payload.get("last_price"),
        "change_pct": market_payload.get("change_pct"),
        "bars_count": market_payload.get("bars_count"),
        "limited_history": market_payload.get("limited_history"),
        **(market_payload.get("indicators") or {}),
    }

    return {
        "symbol": market_payload["symbol"],
        "market": market,
        "currency": currency,
        "timeframe": "1D",
        "trend_bias": ai_output.trend_bias,
        "entry_price": round(ai_output.suggested_entry, 4),
        "stop_loss": round(ai_output.suggested_stop_loss, 4),
        "take_profit": round(ai_output.suggested_take_profit, 4),
        "risk_reward_ratio": risk_reward_ratio,
        "account_capital": round(account_capital, 2),
        "risk_pct": round(risk_pct, 4),
        "position_size": position_size,
        "indicator_snapshot": json.dumps(indicator_snapshot),
        "ai_summary": format_ai_summary(ai_output, sizing_warning=sizing_warning),
        "raw_ai_json": raw_json,
        "model_name": model_name,
    }
