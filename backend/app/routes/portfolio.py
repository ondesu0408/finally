"""Portfolio endpoints.

Handlers are `async def` on purpose: the short SQLite calls run on the event loop,
so no trade can land between the reads that make up one response.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import db
from app.market import MarketDataSource, PriceCache
from app.services import portfolio


class TradeRequest(BaseModel):
    """Body of POST /api/portfolio/trade."""

    ticker: str
    quantity: float
    side: str


def create_portfolio_router(cache: PriceCache, source: MarketDataSource) -> APIRouter:
    """Create the /api/portfolio router."""
    router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])

    @router.get("")
    async def get_portfolio() -> dict:
        """Cash, positions and total value at current prices."""
        return portfolio.get_portfolio(cache)

    @router.post("/trade")
    async def trade(body: TradeRequest) -> dict:
        """Execute a market order; returns the trade and the updated portfolio."""
        try:
            executed = await portfolio.execute_trade(
                body.ticker, body.side, body.quantity, cache, source
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"trade": executed, "portfolio": portfolio.get_portfolio(cache)}

    @router.get("/history")
    async def history() -> list[dict]:
        """The most recent portfolio value snapshots, oldest first."""
        return db.get_snapshots()

    return router
