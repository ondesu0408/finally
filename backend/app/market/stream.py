"""SSE streaming endpoint for live price updates."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator, Awaitable, Callable

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from .cache import PriceCache

logger = logging.getLogger(__name__)

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",  # Disable nginx buffering if proxied
}


def create_stream_router(
    price_cache: PriceCache, interval: float = 0.5, heartbeat: float = 15.0
) -> APIRouter:
    """Create a router with GET /api/stream/prices bound to `price_cache`.

    A new router is built on every call, so the factory can be reused (tests,
    multiple apps) without registering the route twice.
    """
    router = APIRouter(prefix="/api/stream", tags=["streaming"])

    @router.get("/prices")
    async def stream_prices(request: Request) -> StreamingResponse:
        """SSE endpoint for live price updates.

        Streams all tracked ticker prices every ~500ms when anything changed. The
        client connects with EventSource and receives events in the format:

            data: {"AAPL": {"ticker": "AAPL", "price": 190.50, ...}, ...}

        Includes a retry directive so the browser auto-reconnects on
        disconnection (EventSource built-in behavior).
        """
        return StreamingResponse(
            price_events(price_cache, request.is_disconnected, interval, heartbeat),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    return router


def format_prices_event(price_cache: PriceCache) -> str:
    """One SSE `data:` frame with every cached ticker, keyed by symbol."""
    payload = {ticker: update.to_dict() for ticker, update in price_cache.get_all().items()}
    return f"data: {json.dumps(payload)}\n\n"


async def price_events(
    price_cache: PriceCache,
    is_disconnected: Callable[[], Awaitable[bool]],
    interval: float = 0.5,
    heartbeat: float = 15.0,
) -> AsyncGenerator[str, None]:
    """Yield SSE frames until the client disconnects.

    - First frame: `retry: 1000` (EventSource reconnects 1s after a drop).
    - Then, whenever the cache version changed, one frame with the complete current
      state. An empty cache sends nothing until it has had data once; after that an
      empty `data: {}` is sent so clients drop the last removed ticker.
    - A `: keep-alive` comment after `heartbeat` idle seconds stops proxies from
      closing a quiet connection (EventSource ignores comments).
    """
    yield "retry: 1000\n\n"

    last_version = -1
    sent_data = False
    last_sent = time.monotonic()
    logger.debug("SSE client connected")

    try:
        while not await is_disconnected():
            version = price_cache.version
            if version != last_version:
                last_version = version
                if sent_data or len(price_cache):
                    yield format_prices_event(price_cache)
                    sent_data = True
                    last_sent = time.monotonic()

            if time.monotonic() - last_sent >= heartbeat:
                yield ": keep-alive\n\n"
                last_sent = time.monotonic()

            await asyncio.sleep(interval)
    finally:
        logger.debug("SSE client disconnected")
