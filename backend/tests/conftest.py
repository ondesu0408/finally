"""Shared fixtures.

Async tests run under pytest-asyncio's default event loop (asyncio_mode = "auto"
in pyproject.toml), so no loop fixtures are needed here.
"""

import os

# Set before app.main is imported, so loading .env cannot put real keys into a test run.
os.environ.update(MASSIVE_API_KEY="", OPENROUTER_API_KEY="", LLM_MOCK="true")

import pytest
from fastapi.testclient import TestClient

import db
from app import main
from app.market import MarketDataSource, PriceCache


class FakeSource(MarketDataSource):
    """Prices every tracked ticker at 100.00 and never ticks, except UNPRICED."""

    def __init__(self, cache: PriceCache) -> None:
        self.cache = cache
        self.tickers: list[str] = []
        self.stopped = False

    async def start(self, tickers: list[str]) -> None:
        for ticker in tickers:
            await self.add_ticker(ticker)

    async def stop(self) -> None:
        self.stopped = True

    async def add_ticker(self, ticker: str) -> None:
        if ticker not in self.tickers:
            self.tickers.append(ticker)
            if ticker != "UNPRICED":
                self.cache.update(ticker, 100.0)

    async def remove_ticker(self, ticker: str) -> None:
        if ticker in self.tickers:
            self.tickers.remove(ticker)
        self.cache.remove(ticker)

    def get_tickers(self) -> list[str]:
        return list(self.tickers)


@pytest.fixture(autouse=True)
def temp_db_path(tmp_path, monkeypatch):
    """Point every test at its own database file, never the real one."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))


@pytest.fixture
def cache() -> PriceCache:
    return PriceCache()


@pytest.fixture
async def source(cache) -> FakeSource:
    """A started fake source over a freshly seeded database."""
    db.init_db()
    fake = FakeSource(cache)
    await fake.start(db.get_tracked_tickers())
    return fake


@pytest.fixture
def app_source(monkeypatch) -> FakeSource:
    """Make create_app() use this fake source; its `cache` is the app's cache."""
    fake = FakeSource(PriceCache())

    def create(app_cache: PriceCache) -> FakeSource:
        fake.cache = app_cache
        return fake

    monkeypatch.setattr(main, "create_market_data_source", create)
    return fake


@pytest.fixture
def client(app_source):
    """A client for a running app (lifespan included) with fixed prices."""
    with TestClient(main.create_app(), raise_server_exceptions=False) as test_client:
        yield test_client
