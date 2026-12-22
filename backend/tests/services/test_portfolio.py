"""Portfolio valuation, trading rules and tracked tickers."""

import math

import pytest

import db
from app.services.portfolio import execute_trade, get_portfolio, record_snapshot
from app.services.watchlist import remove_ticker


async def test_fresh_portfolio(cache, source):
    assert get_portfolio(cache) == {
        "cash_balance": 10000.0,
        "total_value": 10000.0,
        "unrealized_pnl": 0,
        "positions": [],
    }


async def test_buy_then_price_rise(cache, source):
    trade = await execute_trade(" aapl ", "buy", 10, cache, source)
    assert {k: trade[k] for k in ("ticker", "side", "quantity", "price")} == {
        "ticker": "AAPL",
        "side": "buy",
        "quantity": 10,
        "price": 100.0,
    }
    cache.update("AAPL", 110.0)
    assert get_portfolio(cache) == {
        "cash_balance": 9000.0,
        "total_value": 10100.0,
        "unrealized_pnl": 100.0,
        "positions": [
            {
                "ticker": "AAPL",
                "quantity": 10,
                "avg_cost": 100.0,
                "current_price": 110.0,
                "market_value": 1100.0,
                "unrealized_pnl": 100.0,
                "unrealized_pnl_pct": 10.0,
            }
        ],
    }


async def test_average_cost_is_weighted_and_kept_on_sell(cache, source):
    await execute_trade("AAPL", "buy", 10, cache, source)
    cache.update("AAPL", 130.0)
    await execute_trade("AAPL", "buy", 5, cache, source)
    await execute_trade("AAPL", "sell", 3, cache, source)
    position = get_portfolio(cache)["positions"][0]
    assert (position["quantity"], position["avg_cost"]) == (12, 110.0)


async def test_sell_at_a_loss(cache, source):
    await execute_trade("AAPL", "buy", 10, cache, source)
    cache.update("AAPL", 90.0)
    await execute_trade("AAPL", "sell", 10, cache, source)
    assert get_portfolio(cache)["cash_balance"] == 9900.0
    assert get_portfolio(cache)["positions"] == []


async def test_total_equals_sum_of_rounded_parts(cache, source):
    for ticker, price in (("AAPL", 33.33), ("MSFT", 77.77), ("V", 11.11)):
        cache.update(ticker, price)
        await execute_trade(ticker, "buy", 1.2345, cache, source)
    result = get_portfolio(cache)
    parts = result["cash_balance"] + sum(p["market_value"] for p in result["positions"])
    assert result["total_value"] == round(parts, 2)


async def test_unpriced_position_is_valued_at_cost(cache, source):
    await execute_trade("AAPL", "buy", 10, cache, source)
    cache.remove("AAPL")
    result = get_portfolio(cache)
    assert result["total_value"] == 10000.0
    assert result["positions"][0]["current_price"] == 100.0


@pytest.mark.parametrize(
    ("ticker", "side", "quantity", "message"),
    [
        ("A1", "buy", 1, "invalid ticker"),
        ("AAPL", "hold", 1, "side must be"),
        ("AAPL", "BUY", 1, "side must be"),
        ("AAPL", "buy", 0, "greater than 0"),
        ("AAPL", "buy", -1, "greater than 0"),
        ("AAPL", "buy", 0.00004, "greater than 0"),
        ("AAPL", "buy", math.nan, "finite"),
        ("AAPL", "buy", math.inf, "finite"),
        ("ZZZZ", "buy", 1, "no price available for ZZZZ"),
        ("AAPL", "buy", 101, "cash"),
        ("AAPL", "buy", 1e308, "cash"),
        ("AAPL", "sell", 1, "shares"),
    ],
)
async def test_rejected_trades_change_nothing(cache, source, ticker, side, quantity, message):
    with pytest.raises(ValueError, match=message):
        await execute_trade(ticker, side, quantity, cache, source)
    assert db.get_cash_balance() == 10000.0
    assert db.get_positions() == []
    assert db.get_snapshots() == []


async def test_quantity_is_rounded_to_four_decimals(cache, source):
    trade = await execute_trade("AAPL", "buy", 1.23456, cache, source)
    assert trade["quantity"] == 1.2346


async def test_fractional_lots_can_be_sold_out(cache, source):
    for _ in range(8):
        await execute_trade("AAPL", "buy", 0.1, cache, source)
    assert get_portfolio(cache)["positions"][0]["quantity"] == 0.8
    await execute_trade("AAPL", "sell", 0.8, cache, source)
    assert db.get_positions() == []


async def test_each_trade_records_a_snapshot(cache, source):
    await execute_trade("AAPL", "buy", 10, cache, source)
    cache.update("AAPL", 110.0)
    record_snapshot(cache)
    assert [s["total_value"] for s in db.get_snapshots()] == [10000.0, 10100.0]


async def test_selling_out_untracks_only_unwatched_tickers(cache, source):
    for ticker in ("AAPL", "MSFT"):
        await execute_trade(ticker, "buy", 2, cache, source)
    await remove_ticker("AAPL", source)

    await execute_trade("AAPL", "sell", 1, cache, source)
    assert "AAPL" in source.tickers  # still held

    await execute_trade("AAPL", "sell", 1, cache, source)
    await execute_trade("MSFT", "sell", 2, cache, source)
    assert "AAPL" not in source.tickers
    assert cache.get("AAPL") is None
    assert "MSFT" in source.tickers  # still watched


async def test_unwatched_held_ticker_can_still_be_bought(cache, source):
    await execute_trade("AAPL", "buy", 1, cache, source)
    await remove_ticker("AAPL", source)
    await execute_trade("AAPL", "buy", 1, cache, source)
    assert db.get_positions()[0]["quantity"] == 2
