"""SQLite persistence for FinAlly. See planning/CONTRACTS.md for the interface."""

from .chat import add_chat_message, get_chat_messages
from .connection import USER_ID
from .init import init_db
from .portfolio import (
    InsufficientCashError,
    InsufficientSharesError,
    apply_trade,
    get_cash_balance,
    get_positions,
    get_snapshots,
    record_snapshot,
)
from .watchlist import (
    add_to_watchlist,
    get_tracked_tickers,
    get_watchlist,
    remove_from_watchlist,
)

__all__ = [
    "USER_ID",
    "InsufficientCashError",
    "InsufficientSharesError",
    "add_chat_message",
    "add_to_watchlist",
    "apply_trade",
    "get_cash_balance",
    "get_chat_messages",
    "get_positions",
    "get_snapshots",
    "get_tracked_tickers",
    "get_watchlist",
    "init_db",
    "record_snapshot",
    "remove_from_watchlist",
]
