from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import REPO_ROOT, get_settings
from app.database import get_db, init_db
from app.routers import market, plans, risk, settings as settings_router, trades, watchlist
from app.schemas import HealthResponse


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


def create_app() -> FastAPI:
    cfg = get_settings()
    application = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description="Local-first AI Trading Assistant & Journal API (US stocks & Thai DRs).",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/api/health", response_model=HealthResponse, tags=["System"])
    def health_check() -> HealthResponse:
        current_cfg = get_settings()
        db_ok = False
        try:
            with get_db() as conn:
                conn.execute("SELECT 1").fetchone()
            db_ok = True
        except Exception:
            db_ok = False

        return HealthResponse(
            status="ok",
            app=current_cfg.app_name,
            version=current_cfg.app_version,
            database_ok=db_ok,
            gemini_configured=current_cfg.gemini_configured,
        )

    application.include_router(settings_router.router)
    application.include_router(watchlist.router)
    application.include_router(market.router)
    application.include_router(risk.router)
    application.include_router(plans.router)
    application.include_router(trades.trades_router)
    application.include_router(trades.stats_router)

    # Serve built Vue SPA automatically when present (useful for future packaging)
    frontend_dist = REPO_ROOT / "frontend" / "dist"
    if frontend_dist.is_dir():
        application.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="spa")

    return application


app = create_app()
