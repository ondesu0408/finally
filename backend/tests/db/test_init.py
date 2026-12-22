"""Tests for initialization and connection handling."""

import sqlite3

import pytest

import db
from db.connection import PROJECT_ROOT, connect, db_path

SEED = ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX"]


def test_creates_parent_directory_and_seeds(database):
    assert database.exists()
    assert db.get_cash_balance() == 10000.0
    assert db.get_watchlist() == SEED
    assert db.get_positions() == []
    assert db.get_snapshots() == []
    assert db.get_chat_messages() == []


def test_init_is_idempotent_and_keeps_user_changes():
    db.remove_from_watchlist("AAPL")
    db.apply_trade("MSFT", "buy", 1, 100.0)
    db.init_db()
    assert db.get_watchlist() == SEED[1:]
    assert db.get_cash_balance() == 9900.0


def test_emptied_watchlist_is_not_reseeded():
    for ticker in SEED:
        db.remove_from_watchlist(ticker)
    db.init_db()
    assert db.get_watchlist() == []


@pytest.mark.parametrize("value", [None, ""])
def test_db_path_defaults_when_unset_or_empty(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("DB_PATH")
    else:
        monkeypatch.setenv("DB_PATH", value)
    assert db_path() == PROJECT_ROOT / "db" / "finally.db"
    assert (PROJECT_ROOT / "backend" / "pyproject.toml").exists()


def test_connection_is_closed_after_use():
    with connect() as conn:
        pass
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        conn.execute("SELECT 1")


def test_connection_is_closed_after_error():
    with pytest.raises(RuntimeError), connect() as conn:
        raise RuntimeError
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        conn.execute("SELECT 1")
