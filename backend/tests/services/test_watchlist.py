"""Watchlist operations and tracked tickers."""

import pytest

import db
from app.services.portfolio import execute_trade
from app.services.watchlist import NotOnWatchlistError, add_ticker, get_watchlist, remove_ticker


async def test_rows_follow_insertion_order_and_carry_prices(cache, source):
    cache.update("AAPL", 101.236)
    rows = get_watchlist(cache)
    assert [row["ticker"] for row in rows] == db.get_watchlist()
    assert rows[0] == {"ticker": "AAPL", "price": 101.24, "session_change_percent": 1.24}


async def test_price_fields_are_none_until_priced(cache, source):
    await add_ticker("UNPRICED", source)
    assert get_watchlist(cache)[-1] == {
        "ticker": "UNPRICED",
        "price": None,
        "session_change_percent": None,
    }


async def test_add_normalizes_tracks_and_is_idempotent(cache, source):
    assert await add_ticker(" pypl ", source) == "PYPL"
    assert await add_ticker("PYPL", source) == "PYPL"
    assert db.get_watchlist().count("PYPL") == 1
    assert source.tickers.count("PYPL") == 1


async def test_add_rejects_invalid_ticker(source):
    with pytest.raises(ValueError, match="invalid ticker"):
        await add_ticker("PY-PL", source)


async def test_remove_untracks(cache, source):
    assert await remove_ticker("aapl", source) == "AAPL"
    assert "AAPL" not in source.tickers
    assert cache.get("AAPL") is None


async def test_remove_keeps_tracking_a_held_ticker(cache, source):
    await execute_trade("AAPL", "buy", 1, cache, source)
    await remove_ticker("AAPL", source)
    assert "AAPL" not in db.get_watchlist()
    assert cache.get_price("AAPL") == 100.0


async def test_remove_unknown_ticker(source):
    with pytest.raises(NotOnWatchlistError, match="ZZZZ is not on the watchlist"):
        await remove_ticker("ZZZZ", source)
