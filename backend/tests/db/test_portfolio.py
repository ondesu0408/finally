"""Tests for trades, positions, cash and snapshots."""

import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

import db
from db.connection import connect


def trade_log() -> list[dict]:
    with connect() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM trades ORDER BY executed_at")]


def test_buy_creates_position_and_logs_trade():
    trade = db.apply_trade("AAPL", "buy", 10, 190.5)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z", trade.pop("executed_at"))
    assert trade == {"ticker": "AAPL", "side": "buy", "quantity": 10, "price": 190.5}
    assert db.get_positions() == [{"ticker": "AAPL", "quantity": 10.0, "avg_cost": 190.5}]
    assert db.get_cash_balance() == pytest.approx(8095.0)
    [logged] = trade_log()
    assert trade.items() <= logged.items()


def test_second_buy_weights_average_cost():
    db.apply_trade("AAPL", "buy", 10, 100.0)
    db.apply_trade("AAPL", "buy", 30, 200.0)
    [position] = db.get_positions()
    assert position["quantity"] == 40
    assert position["avg_cost"] == pytest.approx(175.0)


def test_partial_sell_at_a_loss_keeps_average_cost():
    db.apply_trade("AAPL", "buy", 10, 100.0)
    db.apply_trade("AAPL", "sell", 4, 50.0)
    assert db.get_positions() == [{"ticker": "AAPL", "quantity": 6.0, "avg_cost": 100.0}]
    assert db.get_cash_balance() == pytest.approx(9200.0)


def test_selling_everything_deletes_the_position():
    db.apply_trade("AAPL", "buy", 10, 100.0)
    db.apply_trade("AAPL", "sell", 10, 110.0)
    assert db.get_positions() == []
    assert db.get_cash_balance() == pytest.approx(10100.0)
    assert [trade["side"] for trade in trade_log()] == ["buy", "sell"]


@pytest.mark.parametrize(("lot", "count", "total"), [(0.1, 3, 0.3), (0.1, 8, 0.8)])
def test_summed_fractional_lots_can_be_sold_in_full(lot, count, total):
    """Summed floats land just above (0.3) or just below (0.8) the displayed total."""
    for _ in range(count):
        db.apply_trade("AAPL", "buy", lot, 100.0)
    [position] = db.get_positions()
    assert position["quantity"] != total
    db.apply_trade("AAPL", "sell", total, 100.0)
    assert db.get_positions() == []


def test_smallest_tradable_remainder_is_kept():
    db.apply_trade("AAPL", "buy", 1, 100.0)
    db.apply_trade("AAPL", "sell", 0.9999, 100.0)
    [position] = db.get_positions()
    assert position["quantity"] == pytest.approx(0.0001)


def test_buy_can_spend_exactly_all_cash():
    db.apply_trade("AAPL", "buy", 100, 100.0)
    assert db.get_cash_balance() == 0.0


def test_buy_with_insufficient_cash_changes_nothing():
    with pytest.raises(db.InsufficientCashError, match=r"need \$10,001.00, have \$10,000.00"):
        db.apply_trade("AAPL", "buy", 1, 10001.0)
    assert (db.get_cash_balance(), db.get_positions(), trade_log()) == (10000.0, [], [])


def test_sell_more_than_held_changes_nothing():
    db.apply_trade("AAPL", "buy", 5, 100.0)
    with pytest.raises(db.InsufficientSharesError, match="tried to sell 6 AAPL, hold 5"):
        db.apply_trade("AAPL", "sell", 6, 100.0)
    assert db.get_positions()[0]["quantity"] == 5
    assert db.get_cash_balance() == 9500.0
    assert len(trade_log()) == 1


def test_sell_without_position_is_rejected():
    with pytest.raises(db.InsufficientSharesError, match="hold 0"):
        db.apply_trade("AAPL", "sell", 1, 100.0)


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_failure_after_updates_rolls_everything_back(side):
    """The trade log insert is the last statement; make it fail."""
    db.apply_trade("AAPL", "buy", 5, 100.0)
    with connect() as conn:
        conn.execute(
            "CREATE TRIGGER fail_trade BEFORE INSERT ON trades "
            "BEGIN SELECT RAISE(ABORT, 'forced failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="forced failure"):
        db.apply_trade("AAPL", side, 2, 100.0)
    assert db.get_positions() == [{"ticker": "AAPL", "quantity": 5.0, "avg_cost": 100.0}]
    assert db.get_cash_balance() == 9500.0


def test_concurrent_buys_cannot_overspend():
    def buy(_):
        try:
            db.apply_trade("AAPL", "buy", 1, 1000.0)
            return True
        except db.InsufficientCashError:
            return False

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(buy, range(20)))
    assert sum(results) == 10
    assert db.get_cash_balance() == 0.0
    assert db.get_positions()[0]["quantity"] == 10


def test_positions_are_ordered_by_ticker():
    for ticker in ["TSLA", "AAPL", "MSFT"]:
        db.apply_trade(ticker, "buy", 1, 10.0)
    assert [position["ticker"] for position in db.get_positions()] == ["AAPL", "MSFT", "TSLA"]


def test_snapshots_return_most_recent_oldest_first():
    for value in [1.0, 2.0, 3.0]:
        db.record_snapshot(value)
    assert [row["total_value"] for row in db.get_snapshots()] == [1.0, 2.0, 3.0]
    assert [row["total_value"] for row in db.get_snapshots(limit=2)] == [2.0, 3.0]
    assert db.get_snapshots()[0].keys() == {"total_value", "recorded_at"}
