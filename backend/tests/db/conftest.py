"""Fixtures for database tests."""

import pytest

import db


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    """Point DB_PATH at a fresh, initialized temp database and return its path."""
    path = tmp_path / "nested" / "test.db"
    monkeypatch.setenv("DB_PATH", str(path))
    db.init_db()
    return path
