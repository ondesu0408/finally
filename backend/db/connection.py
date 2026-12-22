"""SQLite connection handling and shared helpers."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

USER_ID = "default"

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def db_path() -> Path:
    """Return DB_PATH, or the project default when it is unset or empty."""
    return Path(os.environ.get("DB_PATH") or PROJECT_ROOT / "db" / "finally.db")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Yield a connection; commit on success, roll back on error, always close."""
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def utc_now() -> str:
    """Return the current UTC time as fixed-width ISO 8601, so text order is time order."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def new_id() -> str:
    """Return a new row id."""
    return str(uuid4())
