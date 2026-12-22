"""Executes the actions in an LLM response through the shared services."""

from app.market import MarketDataSource, PriceCache
from app.services import portfolio, watchlist

from .models import LLMResponse, TradeAction, WatchlistAction


async def execute_actions(
    response: LLMResponse, cache: PriceCache, source: MarketDataSource
) -> dict:
    """Run watchlist changes, then trades. A failed action does not stop the others."""
    changes = [await _change_watchlist(change, source) for change in response.watchlist_changes]
    trades = [await _trade(trade, cache, source) for trade in response.trades]
    return {"trades": trades, "watchlist_changes": changes}


async def _change_watchlist(change: WatchlistAction, source: MarketDataSource) -> dict:
    result = {**change.model_dump(), "status": "ok", "error": None}
    run = watchlist.add_ticker if change.action == "add" else watchlist.remove_ticker
    try:
        result["ticker"] = await run(change.ticker, source)
    except (ValueError, watchlist.NotOnWatchlistError) as error:
        result.update(status="error", error=str(error))
    return result


async def _trade(trade: TradeAction, cache: PriceCache, source: MarketDataSource) -> dict:
    result = {**trade.model_dump(), "status": "ok", "price": None, "error": None}
    try:
        fill = await portfolio.execute_trade(
            trade.ticker, trade.side, trade.quantity, cache, source
        )
        result.update({key: fill[key] for key in ("ticker", "quantity", "price")})
    except ValueError as error:
        result.update(status="error", error=str(error))
    return result
