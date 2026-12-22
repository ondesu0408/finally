"""Tests for the watchlist."""

import db


def test_add_appends_in_order():
    assert db.add_to_watchlist("PYPL") is True
    assert db.add_to_watchlist("AMD") is True
    assert db.get_watchlist()[-2:] == ["PYPL", "AMD"]


def test_add_existing_is_a_no_op():
    before = db.get_watchlist()
    assert db.add_to_watchlist("AAPL") is False
    assert db.get_watchlist() == before


def test_remove():
    assert db.remove_from_watchlist("AAPL") is True
    assert db.remove_from_watchlist("AAPL") is False
    assert "AAPL" not in db.get_watchlist()


def test_re_added_ticker_moves_to_the_end():
    db.remove_from_watchlist("AAPL")
    db.add_to_watchlist("AAPL")
    assert db.get_watchlist()[-1] == "AAPL"


def test_tracked_is_sorted_union_of_watchlist_and_positions():
    db.apply_trade("AAPL", "buy", 1, 10.0)
    db.apply_trade("AMD", "buy", 1, 10.0)
    assert db.get_tracked_tickers() == sorted([*db.get_watchlist(), "AMD"])
    db.remove_from_watchlist("AAPL")
    assert "AAPL" in db.get_tracked_tickers()
    db.apply_trade("AAPL", "sell", 1, 10.0)
    assert "AAPL" not in db.get_tracked_tickers()
