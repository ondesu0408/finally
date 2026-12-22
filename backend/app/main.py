"""FastAPI application: API routes, SSE stream, background tasks and the static frontend."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

import db
from app.chat import create_chat_router
from app.market import PriceCache, create_market_data_source, create_stream_router
from app.routes import create_health_router, create_portfolio_router, create_watchlist_router
from app.services.portfolio import record_snapshot

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND_DIR.parent / ".env"
STATIC_DIR = BACKEND_DIR / "static"
SNAPSHOT_INTERVAL = 30.0


async def snapshot_loop(cache: PriceCache, interval: float) -> None:
    """Record the portfolio value now and then every `interval` seconds."""
    while True:
        try:
            record_snapshot(cache)
        except Exception:
            logger.exception("Portfolio snapshot failed")
        await asyncio.sleep(interval)


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Turn FastAPI's 422 error list into a 400 with one readable string."""
    messages = [
        f"{'.'.join(str(part) for part in error['loc'][1:]) or 'body'}: {error['msg']}"
        for error in exc.errors()
    ]
    return JSONResponse({"detail": "; ".join(messages)}, status_code=400)


async def internal_error(request: Request, exc: Exception) -> JSONResponse:
    """Give unexpected errors the common JSON shape (the traceback is still logged)."""
    return JSONResponse({"detail": "Internal server error"}, status_code=500)


def create_app() -> FastAPI:
    """Build the app with its own price cache and market data source."""
    load_dotenv(ENV_FILE)
    cache = PriceCache()
    source = create_market_data_source(cache)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db.init_db()
        await source.start(db.get_tracked_tickers())
        snapshots = asyncio.create_task(snapshot_loop(cache, SNAPSHOT_INTERVAL))
        yield
        snapshots.cancel()
        with suppress(asyncio.CancelledError):
            await snapshots
        await source.stop()

    app = FastAPI(title="FinAlly", lifespan=lifespan)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(Exception, internal_error)

    app.include_router(create_health_router())
    app.include_router(create_stream_router(cache))
    app.include_router(create_portfolio_router(cache, source))
    app.include_router(create_watchlist_router(cache, source))
    app.include_router(create_chat_router(cache, source))

    @app.api_route(
        "/api/{path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    async def unknown_api_path(path: str) -> None:
        """Keep unknown API paths JSON instead of falling through to the static 404 page."""
        raise HTTPException(404, "Not Found")

    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


app = create_app()
