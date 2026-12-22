"""Watchlist endpoints."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.market import MarketDataSource, PriceCache
from app.services import watchlist


class WatchlistRequest(BaseModel):
    """Body of POST /api/watchlist."""

    ticker: str


def create_watchlist_router(cache: PriceCache, source: MarketDataSource) -> APIRouter:
    """Create the /api/watchlist router."""
    router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])

    @router.get("")
    async def get_watchlist() -> list[dict]:
        """Watched tickers with their latest prices, in the order added."""
        return watchlist.get_watchlist(cache)

    @router.post("")
    async def add_ticker(body: WatchlistRequest) -> dict:
        """Add a ticker; a no-op if it is already there."""
        try:
            return {"ticker": await watchlist.add_ticker(body.ticker, source)}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.delete("/{ticker}")
    async def remove_ticker(ticker: str) -> dict:
        """Remove a ticker; 404 if it is not on the watchlist."""
        try:
            return {"ticker": await watchlist.remove_ticker(ticker, source)}
        except watchlist.NotOnWatchlistError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    return router
