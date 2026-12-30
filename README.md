# AI Trading Assistant & Journal (Local-first)

A lightweight, **zero-cost, local-first** trading research & journaling workspace built with **FastAPI**, **SQLite**, **Vue 3 + Vite**, **TradingView `lightweight-charts`**, and **Gemini API (Free Tier)**.

Supports both **US equities (`USD`, fractional shares)** and **Thai DRs (`.BK` / `THB`, integer units)** out of the box — all data stays strictly inside a single local SQLite file (`data/app.db`).

> **Disclaimer:** For educational, research, and journaling purposes only — **not financial advice**. Always do your own due diligence and manage risk responsibly.

![Dashboard Preview](docs/dashboard-preview.png)

---

## Key Engineering Decisions

| Decision | Why It Matters |
| :--- | :--- |
| **Deterministic Math vs AI Reasoning** | Gemini (`google-genai` structured JSON) suggests market context, thesis, risks, and invalidation criteria. **All position sizing, R:R, PnL, and R-multiple calculations run deterministically in [`risk.py`](backend/app/risk.py)** and floor share counts down so actual risk never exceeds the budget. |
| **Pure `pandas` Indicators** | `EMA20`, `EMA50`, `RSI14` (Wilder), `MACD(12,26,9)`, and `ATR14` are computed in ~70 lines of pure `pandas` — avoiding `pandas-ta` version/NumPy breakage and making offline unit testing fast and deterministic. |
| **Dual-Market Currency Isolation** | US stocks (`USD`) and Thai DRs (`THB`) are never mixed into a misleading combined PnL figure. Journal stats report `Win Rate`, `Total PnL`, `Avg R`, and `Profit Factor` separately per currency. |
| **SQLite TTL Cache (`WAL` Mode)** | Market OHLCV payloads are cached in SQLite (`cache_ttl_minutes`, configurable) to keep the dashboard snappy and avoid Yahoo Finance rate limits. |
| **Auditability & Plan-to-Trade Linking** | Every AI plan saves a full `indicator_snapshot` JSON + `raw_ai_json`. Executed trades optionally link back via `plan_id` (`ON DELETE SET NULL`) so you can compare planned setups vs actual outcomes. |
| **BYOK & Zero Cloud Cost** | Bring your own Gemini Free Tier API key in `.env`. FastAPI also automatically serves `frontend/dist` when built, making future single-package distribution straightforward. |

---

## Architecture

```mermaid
flowchart LR
    UI["Vue 3 + Vite + lightweight-charts"] -->|REST JSON| API["FastAPI Backend"]
    API --> RISK["risk.py (Position Size & PnL)"]
    API --> MKT["market_data.py (yfinance + pure pandas)"]
    API --> AI["ai_planner.py (google-genai Structured JSON)"]
    API --> DB[("SQLite (WAL Mode)")]
    MKT -->|TTL Cache| DB
    MKT -->|OHLCV| YF["Yahoo Finance"]
    AI -->|Free Tier| GEM["Gemini API"]
```

---

## Features (MVP v0.1.0)

- **Dashboard & Watchlist:** Add US tickers (`NVDA`, `MSFT`, `QQQM`) or Thai DRs (`NVDA80` auto-normalized to `NVDA80.BK`), filter by market, live/cached prices, `RSI14`, `EMA20/EMA50`, trend badges (`BULLISH`/`BEARISH`/`NEUTRAL`), `<50d` limited-history warning for newly listed DRs.
- **Interactive 6M Candlestick Chart:** Built with TradingView `lightweight-charts` v4 displaying `EMA20`, `EMA50`, and dashed `Entry` / `SL` / `TP` lines from the latest AI plan.
- **AI Trade Plan Generator:** Uses `google-genai` structured output (`AIPlanOutput` Pydantic schema), validates LONG ordering (`SL < Entry < TP`), attaches deterministic sizing, and lets you send the setup directly into the Journal.
- **Standalone Risk Calculator:** Instant calculation with no AI latency; supports capital-limited capping and visual capital utilization bar.
- **Trading Journal & Analytics:** Open/close trades, auto-calculate net `PnL` (including fees) and `R-multiple`, track psychology tags (`Plan`, `Calm`, `FOMO`, `Revenge`, etc.), and inspect separate `USD`/`THB` stats plus emotion breakdown.
- **Settings & System Health:** Configure default `USD`/`THB` capital, default `% risk`, cache TTL, and verify DB + Gemini API key status.

---

## Quick Start (Windows / PowerShell)

### Option A — One-command launcher
```powershell
.\start.ps1
```

### Option B — Manual setup (3 steps)
```powershell
# 1. Backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item ..\.env.example ..\.env   # optional: add GEMINI_API_KEY
uvicorn app.main:app --reload
```
```powershell
# 2. Frontend (new terminal)
cd frontend
npm install
npm run dev
```
Open **http://localhost:5173** (API Swagger Docs: **http://127.0.0.1:8000/docs**).

---

## Running Tests

All unit and API integration tests run **100% offline** (using temporary SQLite DBs and mocked `yfinance` / Gemini calls):

```powershell
cd backend
pytest -v
```

Test suites:
- `tests/test_risk.py` — fractional US sizing, integer TH DR flooring, capital-limited cap, validation, PnL & R-multiple.
- `tests/test_indicators.py` — pure `pandas` EMA/RSI/MACD/ATR, trend bias, short DR history, `yfinance` MultiIndex flattening.
- `tests/test_api.py` — health, settings, watchlist CRUD + `.BK` normalization + duplicate `409`, risk endpoint.
- `tests/test_market_api.py` — SQLite TTL cache hit/bypass, `validate_ticker`, `include_market`.
- `tests/test_plans_and_trades.py` — mocked Gemini plan generation, missing key `503`, rate limit `429`, invalid AI level warning, plan-to-trade FK linking, journal stats currency isolation.

---

## API Overview

| Group | Endpoints |
| :--- | :--- |
| System | `GET /api/health` |
| Settings | `GET /api/settings`, `PUT /api/settings` |
| Watchlist | `GET /api/watchlist?include_market=true`, `POST /api/watchlist?validate_ticker=true`, `PATCH /api/watchlist/{id}`, `DELETE /api/watchlist/{id}` |
| Market Data | `GET /api/market/{symbol}?market=US\|TH&refresh=false` |
| Risk Engine | `POST /api/risk/calculate` |
| AI Plans | `POST /api/plans/generate`, `GET /api/plans`, `GET /api/plans/{id}`, `DELETE /api/plans/{id}` |
| Journal | `GET /api/trades`, `POST /api/trades`, `PATCH /api/trades/{id}/close`, `DELETE /api/trades/{id}`, `GET /api/journal/stats` |

---

## Project Structure

```text
ai-trading-local/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, CORS, lifespan, optional SPA static mount
│   │   ├── config.py            # .env settings (pydantic-settings)
│   │   ├── database.py          # SQLite WAL connection & 5-table schema
│   │   ├── schemas.py           # Pydantic v2 models & symbol normalization
│   │   ├── risk.py              # Pure deterministic position sizing & PnL engine
│   │   ├── market_data.py       # yfinance fetcher, pure pandas indicators, TTL cache
│   │   ├── ai_planner.py        # google-genai structured output planner
│   │   └── routers/             # settings, watchlist, market, risk, plans, trades
│   ├── tests/                   # Offline pytest suite
│   ├── pyproject.toml
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── lib/                 # api.js & format.js
│   │   ├── components/          # PriceChart.vue (lightweight-charts), AiPlanModal.vue
│   │   ├── views/               # Dashboard, Calculator, Journal, Settings
│   │   ├── App.vue
│   │   └── style.css
│   ├── vite.config.js
│   └── package.json
├── .env.example
├── .gitignore
├── start.ps1
└── README.md
```

---

## Roadmap (v0.2+)
- Export trades & plans to **CSV / Markdown**
- Simple **single-file / Docker Compose** distribution bundle (auto-serves `frontend/dist`)
- Strategy tag analytics & equity curve chart
- Basic rule-based backtest sandbox
