"""Massive (formerly Polygon.io) REST API client for real market data."""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Literal

from massive import RESTClient
from massive.exceptions import BadResponse
from massive.rest.models import SnapshotMarketType, TickerSnapshot

from .cache import PriceCache
from .interface import MarketDataSource

logger = logging.getLogger(__name__)

Mode = Literal["snapshot", "eod"]


# --- Pure helpers (no I/O) ---


def snapshot_price(snap: TickerSnapshot) -> float | None:
    """Best available current price: last trade -> minute close -> day close -> prev close.

    Snapshot data is cleared daily at 9:00 PM ET, so the later fields are fallbacks
    for when the earlier ones are missing or zero.
    """
    candidates = (
        snap.last_trade.price if snap.last_trade else None,
        snap.min.close if snap.min else None,
        snap.day.close if snap.day else None,
        snap.prev_day.close if snap.prev_day else None,
    )
    return next((p for p in candidates if p), None)


def snapshot_timestamp(snap: TickerSnapshot) -> float | None:
    """Unix seconds of the last trade, else of the snapshot update (both are nanoseconds)."""
    ns = (snap.last_trade.sip_timestamp if snap.last_trade else None) or snap.updated
    return ns / 1e9 if ns else None


def latest_daily_closes(
    client: RESTClient, today: date | None = None, max_days_back: int = 5
) -> dict[str, float]:
    """Close for every US stock on the most recent trading day that has data (blocking).

    Weekends, holidays and today-before-data-is-ready return no results, so walk
    back one day at a time (one request each).
    """
    day = today or date.today()
    for _ in range(max_days_back):
        bars = client.get_grouped_daily_aggs(day.isoformat(), adjusted=True)
        if bars:
            return {b.ticker: b.close for b in bars if b.ticker and b.close}
        day -= timedelta(days=1)
    return {}


def _not_authorized(exc: BadResponse) -> bool:
    return "NOT_AUTHORIZED" in str(exc)


# --- Data source ---


class MassiveDataSource(MarketDataSource):
    """MarketDataSource backed by the Massive REST API.

    Two modes, chosen automatically on the first poll:
      - snapshot: GET /v2/snapshot/locale/us/markets/stocks/tickers for all tracked
        tickers in one call, every `poll_interval` seconds (Starter plan and up).
      - eod: free (Basic) keys get 403 NOT_AUTHORIZED from the snapshot endpoint, so
        fall back to grouped daily closes, refreshed every `eod_interval` seconds.

    The RESTClient is synchronous, so calls run in a worker thread.
    """

    def __init__(
        self,
        api_key: str,
        price_cache: PriceCache,
        poll_interval: float = 15.0,
        eod_interval: float = 3600.0,
        client: RESTClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._client = client if client is not None else RESTClient(api_key=api_key)
        self._cache = price_cache
        self._poll_interval = poll_interval
        self._eod_interval = eod_interval
        self._tickers: list[str] = []
        self._mode: Mode = "snapshot"
        self._eod_closes: dict[str, float] = {}
        self._task: asyncio.Task | None = None

    @property
    def mode(self) -> Mode:
        return self._mode

    async def start(self, tickers: list[str]) -> None:
        if self._task is not None:
            raise RuntimeError("MassiveDataSource already started")
        self._tickers = list(dict.fromkeys(tickers))  # dedupe, keep order

        # Immediate first poll: detects the mode and fills the cache
        await self._poll_once()

        self._task = asyncio.create_task(self._poll_loop(), name="massive-poller")
        logger.info("Massive poller started: %d tickers, mode=%s", len(self._tickers), self._mode)

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        logger.info("Massive poller stopped")

    async def add_ticker(self, ticker: str) -> None:
        if ticker in self._tickers:
            return
        self._tickers.append(ticker)
        if self._mode == "eod":
            close = self._eod_closes.get(ticker)
            if close:
                self._cache.update(ticker=ticker, price=close)
        else:
            # Price it now rather than on the next poll, so "add then trade" works
            await self._poll_once([ticker])
        logger.info("Massive: added ticker %s", ticker)

    async def remove_ticker(self, ticker: str) -> None:
        self._tickers = [t for t in self._tickers if t != ticker]
        self._cache.remove(ticker)
        logger.info("Massive: removed ticker %s", ticker)

    def get_tickers(self) -> list[str]:
        return list(self._tickers)

    # --- Internal ---

    async def _poll_loop(self) -> None:
        """Poll on interval. First poll already happened in start()."""
        while True:
            interval = self._eod_interval if self._mode == "eod" else self._poll_interval
            await asyncio.sleep(interval)
            await self._poll_once()

    async def _poll_once(self, tickers: list[str] | None = None) -> None:
        """One poll of `tickers` (default: all tracked). Never raises."""
        tickers = list(self._tickers) if tickers is None else list(tickers)
        if not tickers:
            return  # an empty list would fetch the entire market

        try:
            if self._mode == "snapshot":
                try:
                    await self._poll_snapshot(tickers)
                    return
                except BadResponse as e:
                    if not _not_authorized(e):
                        raise
                    logger.warning(
                        "Massive key has no snapshot access (free plan); "
                        "switching to end-of-day prices, refreshed every %.0fs",
                        self._eod_interval,
                    )
                    self._mode = "eod"
            await self._poll_eod()
        except Exception as e:
            # Common failures: 401 (bad key), 429 after retries, network errors.
            # Don't re-raise — the loop will retry on the next interval.
            logger.error("Massive poll failed: %s", e)

    async def _poll_snapshot(self, tickers: list[str]) -> None:
        snapshots = await asyncio.to_thread(
            self._client.get_snapshot_all, SnapshotMarketType.STOCKS, tickers=tickers
        )
        written = 0
        for snap in snapshots:
            # Skip tickers removed while the request was in flight
            if snap.ticker not in self._tickers:
                continue
            price = snapshot_price(snap)
            if price:
                self._cache.update(
                    ticker=snap.ticker, price=price, timestamp=snapshot_timestamp(snap)
                )
                written += 1
            else:
                logger.warning("Massive: no usable price in snapshot for %s", snap.ticker)
        logger.debug("Massive snapshot: %d/%d tickers priced", written, len(tickers))

    async def _poll_eod(self) -> None:
        closes = await asyncio.to_thread(latest_daily_closes, self._client)
        if not closes:
            logger.warning("Massive: no daily summary found in the last 5 days")
            return
        self._eod_closes = closes
        for ticker in list(self._tickers):
            if ticker in closes:
                self._cache.update(ticker=ticker, price=closes[ticker])
