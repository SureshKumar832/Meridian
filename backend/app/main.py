"""FastAPI application entrypoint with lifecycle management, CORS, and SPA serving."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api.routes import router as research_router
from app.config import get_settings
from app.database.session import close_db, get_engine, init_db
from app.schemas.api import HealthResponse
from app.utils.logging import configure_logging

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    logger.info(
        "Started %s (env=%s, llm_configured=%s, search_configured=%s)",
        settings.app_name,
        settings.app_env,
        settings.llm_configured,
        settings.search_configured,
    )
    yield
    await close_db()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Production-oriented multi-agent Autonomous Research Analyst platform "
        "powered by LangGraph, Groq API, Tavily Search, and SQLAlchemy."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponse, tags=["system"])
async def health_check() -> HealthResponse:
    db_status = "ok"
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning("Health check DB error: %s", exc)
        db_status = "error"

    return HealthResponse(
        status="ok" if db_status == "ok" else "degraded",
        service=settings.app_name,
        environment=settings.app_env,
        database=db_status,
        llm_configured=settings.llm_configured,
        search_configured=settings.search_configured,
    )


app.include_router(research_router)


# Single-service deployment: serve built React frontend if present
def _resolve_static_dir() -> Path | None:
    candidates: list[Path] = []
    if settings.static_dir.strip():
        candidates.append(Path(settings.static_dir.strip()))
    base_dir = Path(__file__).resolve().parent.parent  # backend/
    candidates.extend([base_dir / "static", base_dir.parent / "frontend" / "dist"])
    for cand in candidates:
        if cand.is_dir() and (cand / "index.html").is_file():
            return cand
    return None


_static_dir = _resolve_static_dir()
if _static_dir is not None:
    _assets_dir = _static_dir / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        requested = (_static_dir / full_path).resolve()
        if (
            full_path
            and str(requested).startswith(str(_static_dir.resolve()))
            and requested.is_file()
        ):
            return FileResponse(str(requested))
        return FileResponse(str(_static_dir / "index.html"))
