"""Watchlist operations, keeping the market data source in step with the database."""

from __future__ import annotations

import db
from app.market import MarketDataSource, PriceCache, normalize_ticker


class NotOnWatchlistError(LookupError):
    """The ticker to remove is not on the watchlist."""


def get_watchlist(cache: PriceCache) -> list[dict]:
    """The GET /api/watchlist response; price fields are None until a price arrives."""
    rows = []
    for ticker in db.get_watchlist():
        update = cache.get(ticker)
        rows.append(
            {
                "ticker": ticker,
                "price": update.price if update else None,
                "session_change_percent": round(update.session_change_percent, 2)
                if update
                else None,
            }
        )
    return rows


async def add_ticker(ticker: str, source: MarketDataSource) -> str:
    """Watch and track a ticker (no-op if already watched). Returns the normalized ticker."""
    ticker = normalize_ticker(ticker)
    db.add_to_watchlist(ticker)
    await source.add_ticker(ticker)
    return ticker


async def remove_ticker(ticker: str, source: MarketDataSource) -> str:
    """Unwatch a ticker, and stop tracking it unless a position is still held."""
    ticker = normalize_ticker(ticker)
    if not db.remove_from_watchlist(ticker):
        raise NotOnWatchlistError(f"{ticker} is not on the watchlist")
    if ticker not in db.get_tracked_tickers():
        await source.remove_ticker(ticker)
    return ticker
