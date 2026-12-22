"""Chat fixtures: real db (temp file) and services, fixed prices, no network."""

from types import SimpleNamespace

import litellm
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import db
from app.chat import create_chat_router
from app.market import MarketDataSource, PriceCache


class FixedSource(MarketDataSource):
    """Prices every tracked ticker at 100."""

    def __init__(self, cache: PriceCache) -> None:
        self.cache = cache

    async def start(self, tickers):
        for ticker in tickers:
            self.cache.update(ticker, 100.0)

    async def stop(self):
        pass

    async def add_ticker(self, ticker):
        self.cache.update(ticker, 100.0)

    async def remove_ticker(self, ticker):
        self.cache.remove(ticker)

    def get_tickers(self):
        return list(self.cache.get_all())


class FakeLLM:
    """Stands in for litellm.acompletion; records calls and returns or raises `reply`."""

    def __init__(self) -> None:
        self.calls = []
        self.reply = '{"message": "Hi", "trades": [], "watchlist_changes": []}'

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.reply, Exception):
            raise self.reply
        message = SimpleNamespace(content=self.reply)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture(autouse=True)
def environment(monkeypatch, tmp_path):
    """Temp database, fake key, mock mode off."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-secret-key")
    monkeypatch.setenv("LLM_MOCK", "false")
    db.init_db()


@pytest.fixture(autouse=True)
def llm(monkeypatch) -> FakeLLM:
    fake = FakeLLM()
    monkeypatch.setattr(litellm, "acompletion", fake)
    return fake


@pytest.fixture
def client() -> TestClient:
    cache = PriceCache()
    for ticker in db.get_tracked_tickers():
        cache.update(ticker, 100.0)
    app = FastAPI()
    app.include_router(create_chat_router(cache, FixedSource(cache)))
    return TestClient(app)
