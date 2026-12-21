from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

# Ensure repo root (for mcp_servers) and backend/ (for app) are importable
_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
for _p in (str(_REPO_ROOT), str(_BACKEND_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import PRIVATE_PORTFOLIO_PATH, router as api_router
from app.auth import get_authenticated_user
from app.config import get_settings
from app.db.database import dispose_db, init_db, load_preset_seeds_if_empty
from app.monitor import run_daily_alert_loop
from app.observability import get_observability

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
    try:
        await init_db()
        await load_preset_seeds_if_empty()
    except Exception as exc:
        logger.warning("Startup DB initialization warning: %s", exc)
    stop_event = asyncio.Event()
    alert_task: asyncio.Task[None] | None = None
    if settings.daily_alert_enabled:
        alert_task = asyncio.create_task(run_daily_alert_loop(stop_event, PRIVATE_PORTFOLIO_PATH))
    yield
    stop_event.set()
    if alert_task is not None:
        alert_task.cancel()
        try:
            await alert_task
        except asyncio.CancelledError:
            pass
    get_observability().shutdown()
    await dispose_db()


def create_app() -> FastAPI:
    app = FastAPI(
        title="InvestGenius API (投资天才)",
        version="1.6.0",
        description="InvestGenius (投资天才) — AI Long-Term Value & Anti-FOMO Equity Research Terminal API",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    _PUBLIC_API_PATHS = {
        "/api/health",
        "/api/auth/status",
        "/api/auth/login",
        "/api/auth/logout",
    }

    @app.middleware("http")
    async def auth_gate_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        settings = get_settings()
        path = request.url.path
        if (
            settings.auth_enabled
            and request.method != "OPTIONS"
            and path.startswith("/api/")
            and path not in _PUBLIC_API_PATHS
        ):
            if get_authenticated_user(request, settings) is None:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Authentication required. Please sign in."},
                )
        return await call_next(request)

    app.include_router(api_router)

    # Single-process static frontend serving (used when running locally without Docker/Nginx)
    frontend_dist = _REPO_ROOT / "frontend" / "dist"
    if (frontend_dist / "index.html").is_file():
        assets_dir = frontend_dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> FileResponse:
            candidate = (frontend_dist / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and frontend_dist.resolve() in candidate.parents
            ):
                return FileResponse(str(candidate))
            return FileResponse(str(frontend_dist / "index.html"))

    return app


app = create_app()
