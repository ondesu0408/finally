"""Portfolio valuation and trade execution."""

from __future__ import annotations

import math

import db
from app.market import MarketDataSource, PriceCache, normalize_ticker


def _value_position(position: dict, cache: PriceCache) -> dict:
    """Value one position at its cached price, or at avg_cost if it has no price."""
    quantity, avg_cost = position["quantity"], position["avg_cost"]
    price = cache.get_price(position["ticker"])
    if price is None:
        price = avg_cost
    return {
        "ticker": position["ticker"],
        "quantity": round(quantity, 4),
        "avg_cost": round(avg_cost, 2),
        "current_price": round(price, 2),
        "market_value": round(quantity * price, 2),
        "unrealized_pnl": round(quantity * (price - avg_cost), 2),
        "unrealized_pnl_pct": round((price - avg_cost) / avg_cost * 100, 2),
    }


def get_portfolio(cache: PriceCache) -> dict:
    """The GET /api/portfolio response. Totals are sums of the rounded parts, so they add up."""
    cash = round(db.get_cash_balance(), 2)
    positions = [_value_position(p, cache) for p in db.get_positions()]
    return {
        "cash_balance": cash,
        "total_value": round(cash + sum(p["market_value"] for p in positions), 2),
        "unrealized_pnl": round(sum(p["unrealized_pnl"] for p in positions), 2),
        "positions": positions,
    }


def record_snapshot(cache: PriceCache) -> None:
    """Store the current total portfolio value."""
    db.record_snapshot(get_portfolio(cache)["total_value"])


async def execute_trade(
    ticker: str, side: str, quantity: float, cache: PriceCache, source: MarketDataSource
) -> dict:
    """Fill a market order at the cached price; raise ValueError if it is not valid.

    There is no await between reading the price and applying the trade, so the
    price and the balances cannot change in between.
    """
    ticker = normalize_ticker(ticker)
    if side not in ("buy", "sell"):
        raise ValueError("side must be 'buy' or 'sell'")
    if not math.isfinite(quantity):
        raise ValueError("quantity must be a finite number")
    quantity = round(quantity, 4)
    if quantity <= 0:
        raise ValueError("quantity must be greater than 0")
    price = cache.get_price(ticker)
    if price is None:
        raise ValueError(f"no price available for {ticker}")

    trade = db.apply_trade(ticker, side, quantity, price)
    record_snapshot(cache)
    if ticker not in db.get_tracked_tickers():
        await source.remove_ticker(ticker)
    return trade
