"""Cash, positions, trades and portfolio snapshots."""

import sqlite3

from .connection import USER_ID, connect, new_id, utc_now

# Quantities closer than this are equal; absorbs float error from summed fractional lots.
QUANTITY_EPSILON = 1e-6


class InsufficientCashError(ValueError):
    """The buy costs more than the available cash."""


class InsufficientSharesError(ValueError):
    """The sell exceeds the held quantity."""


def get_cash_balance() -> float:
    """Return the available cash."""
    with connect() as conn:
        return _cash(conn)


def get_positions() -> list[dict]:
    """Return open positions ordered by ticker."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT ticker, quantity, avg_cost FROM positions WHERE user_id = ? ORDER BY ticker",
            (USER_ID,),
        ).fetchall()
    return [dict(row) for row in rows]


def apply_trade(ticker: str, side: str, quantity: float, price: float) -> dict:
    """Validate and apply a trade to cash, position and trade log in one transaction."""
    trade = {
        "ticker": ticker,
        "side": side,
        "quantity": quantity,
        "price": price,
        "executed_at": utc_now(),
    }
    with connect() as conn:
        # Take the write lock before reading, so concurrent trades cannot use stale balances.
        conn.execute("BEGIN IMMEDIATE")
        if side == "buy":
            _buy(conn, trade)
        else:
            _sell(conn, trade)
        conn.execute(
            "INSERT INTO trades "
            "VALUES (:id, :user, :ticker, :side, :quantity, :price, :executed_at)",
            {"id": new_id(), "user": USER_ID, **trade},
        )
    return trade


def _buy(conn: sqlite3.Connection, trade: dict) -> None:
    """Debit cash and add the lot at the quantity-weighted average cost."""
    cost = trade["quantity"] * trade["price"]
    cash = _cash(conn)
    if cost > cash:
        raise InsufficientCashError(f"insufficient cash: need ${cost:,.2f}, have ${cash:,.2f}")
    conn.execute(
        """
        INSERT INTO positions VALUES (:id, :user, :ticker, :quantity, :price, :executed_at)
        ON CONFLICT (user_id, ticker) DO UPDATE SET
            avg_cost = (quantity * avg_cost + excluded.quantity * excluded.avg_cost)
                       / (quantity + excluded.quantity),
            quantity = quantity + excluded.quantity,
            updated_at = excluded.updated_at
        """,
        {"id": new_id(), "user": USER_ID, **trade},
    )
    _add_cash(conn, -cost)


def _sell(conn: sqlite3.Connection, trade: dict) -> None:
    """Credit cash and reduce the position, deleting it when nothing remains."""
    ticker, quantity = trade["ticker"], trade["quantity"]
    key = (USER_ID, ticker)
    row = conn.execute(
        "SELECT quantity FROM positions WHERE user_id = ? AND ticker = ?", key
    ).fetchone()
    held = row["quantity"] if row else 0.0
    remaining = held - quantity
    if remaining < -QUANTITY_EPSILON:
        raise InsufficientSharesError(
            f"insufficient shares: tried to sell {quantity:.10g} {ticker}, hold {held:.10g}"
        )
    if remaining < QUANTITY_EPSILON:
        conn.execute("DELETE FROM positions WHERE user_id = ? AND ticker = ?", key)
    else:
        conn.execute(
            "UPDATE positions SET quantity = ?, updated_at = ? WHERE user_id = ? AND ticker = ?",
            (remaining, trade["executed_at"], *key),
        )
    _add_cash(conn, quantity * trade["price"])


def _cash(conn: sqlite3.Connection) -> float:
    row = conn.execute("SELECT cash_balance FROM users_profile WHERE id = ?", (USER_ID,)).fetchone()
    return row["cash_balance"]


def _add_cash(conn: sqlite3.Connection, amount: float) -> None:
    conn.execute(
        "UPDATE users_profile SET cash_balance = cash_balance + ? WHERE id = ?", (amount, USER_ID)
    )


def record_snapshot(total_value: float) -> None:
    """Store the current total portfolio value."""
    with connect() as conn:
        conn.execute(
            "INSERT INTO portfolio_snapshots VALUES (?, ?, ?, ?)",
            (new_id(), USER_ID, total_value, utc_now()),
        )


def get_snapshots(limit: int = 1000) -> list[dict]:
    """Return the most recent snapshots, oldest first."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT total_value, recorded_at FROM portfolio_snapshots WHERE user_id = ? "
            "ORDER BY recorded_at DESC, rowid DESC LIMIT ?",
            (USER_ID, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]
