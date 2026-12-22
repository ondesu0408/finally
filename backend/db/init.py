"""Schema creation and default seed data."""

import sqlite3
from pathlib import Path

from .connection import USER_ID, connect, db_path, new_id, utc_now

SCHEMA = Path(__file__).with_name("schema.sql")
DEFAULT_CASH = 10000.0
DEFAULT_WATCHLIST = ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX"]


def init_db() -> None:
    """Create any missing tables, and seed default data if there is no user profile."""
    db_path().parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA.read_text())
        if conn.execute("SELECT 1 FROM users_profile WHERE id = ?", (USER_ID,)).fetchone() is None:
            _seed(conn)


def _seed(conn: sqlite3.Connection) -> None:
    """Insert the default profile and watchlist."""
    now = utc_now()
    conn.execute("INSERT INTO users_profile VALUES (?, ?, ?)", (USER_ID, DEFAULT_CASH, now))
    conn.executemany(
        "INSERT INTO watchlist VALUES (?, ?, ?, ?)",
        [(new_id(), USER_ID, ticker, now) for ticker in DEFAULT_WATCHLIST],
    )
