"""Abstract interface for market data sources."""

from __future__ import annotations

from abc import ABC, abstractmethod


class MarketDataSource(ABC):
    """Contract for market data providers.

    Implementations push price updates into a shared PriceCache on their own
    schedule. Downstream code never calls the data source directly for prices —
    it reads from the cache.

    Contract (both implementations):
      - Tickers passed in are already normalized (app.market.normalize_ticker).
        Sources do not validate.
      - start() writes an initial price for every ticker it can before returning,
        so the first SSE event and the first trade have data.
      - A failing step/poll is logged and retried next cycle; the task never dies.
      - remove_ticker() always removes the ticker from the cache.

    Lifecycle:
        source = create_market_data_source(cache)
        await source.start(["AAPL", "GOOGL", ...])
        # ... app runs ...
        await source.add_ticker("TSLA")
        await source.remove_ticker("GOOGL")
        # ... app shutting down ...
        await source.stop()
    """

    @abstractmethod
    async def start(self, tickers: list[str]) -> None:
        """Begin producing price updates for the given tickers.

        Starts a background task that periodically writes to the PriceCache.
        Call once; a second call raises RuntimeError.
        """

    @abstractmethod
    async def stop(self) -> None:
        """Stop the background task and release resources.

        Safe to call multiple times. After stop(), the source will not write
        to the cache again.
        """

    @abstractmethod
    async def add_ticker(self, ticker: str) -> None:
        """Track a ticker (no-op if already tracked) and price it as soon as possible.

        The simulator prices it before returning; Massive fetches it immediately
        (snapshot mode) or uses the in-memory daily close (end-of-day mode).
        """

    @abstractmethod
    async def remove_ticker(self, ticker: str) -> None:
        """Stop tracking a ticker and remove it from the cache (no-op if not tracked)."""

    @abstractmethod
    def get_tickers(self) -> list[str]:
        """Return the current list of actively tracked tickers."""
