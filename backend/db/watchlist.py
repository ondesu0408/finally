"""Watchlist queries."""

from .connection import USER_ID, connect, new_id, utc_now


def get_watchlist() -> list[str]:
    """Return watched tickers in the order added."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT ticker FROM watchlist WHERE user_id = ? ORDER BY added_at, rowid", (USER_ID,)
        ).fetchall()
    return [row["ticker"] for row in rows]


def add_to_watchlist(ticker: str) -> bool:
    """Add a ticker. Return False if it was already there."""
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO watchlist VALUES (?, ?, ?, ?) ON CONFLICT (user_id, ticker) DO NOTHING",
            (new_id(), USER_ID, ticker, utc_now()),
        )
    return cursor.rowcount == 1


def remove_from_watchlist(ticker: str) -> bool:
    """Remove a ticker. Return False if it was not there."""
    with connect() as conn:
        cursor = conn.execute(
            "DELETE FROM watchlist WHERE user_id = ? AND ticker = ?", (USER_ID, ticker)
        )
    return cursor.rowcount == 1


def get_tracked_tickers() -> list[str]:
    """Return the union of watched and held tickers, sorted."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT ticker FROM watchlist WHERE user_id = :user "
            "UNION SELECT ticker FROM positions WHERE user_id = :user ORDER BY ticker",
            {"user": USER_ID},
        ).fetchall()
    return [row["ticker"] for row in rows]
