# Market Data Backend — Detailed Design

Implementation-ready design for the FinAlly market data subsystem: the unified interface, the
shared price cache, the GBM simulator, the Massive (formerly Polygon.io) REST poller, the SSE
endpoint, and how the rest of the backend plugs into it.

This document **supersedes** `planning/archive/MARKET_DATA_DESIGN.md` and consolidates
`MARKET_INTERFACE.md`, `MARKET_SIMULATOR.md` and `MASSIVE_API.md` into the target code. Those three
remain the background references (API facts, simulator math); this one is the code to write.

Everything here lives under `backend/app/market/` unless stated otherwise. Most of it already
exists (see `MARKET_DATA_SUMMARY.md`); §15 lists exactly what changes versus the current code. Each
full-module listing below is the complete target file, so an agent can replace the file with it.

---

## Table of Contents

1. [Goals and Requirements](#1-goals-and-requirements)
2. [Architecture](#2-architecture)
3. [File Layout and Public API](#3-file-layout-and-public-api)
4. [Data Model — `models.py`](#4-data-model--modelspy)
5. [Price Cache — `cache.py`](#5-price-cache--cachepy)
6. [Unified Interface — `interface.py`](#6-unified-interface--interfacepy)
7. [Ticker Normalization — `tickers.py`](#7-ticker-normalization--tickerspy)
8. [Simulator — `seed_prices.py`, `simulator.py`](#8-simulator)
9. [Massive API Source — `massive_client.py`](#9-massive-api-source--massive_clientpy)
10. [Factory — `factory.py`](#10-factory--factorypy)
11. [SSE Endpoint — `stream.py`](#11-sse-endpoint--streampy)
12. [Package Exports — `__init__.py`](#12-package-exports--__init__py)
13. [Integration with the Rest of the Backend](#13-integration-with-the-rest-of-the-backend)
14. [Testing](#14-testing)
15. [Changes vs Current Code](#15-changes-vs-current-code)
16. [Edge Cases and Error Handling](#16-edge-cases-and-error-handling)
17. [Configuration Summary](#17-configuration-summary)

---

## 1. Goals and Requirements

From PLAN.md §5, §6, §8:

| Requirement | Where it is met |
|---|---|
| One interface, two implementations, chosen by `MASSIVE_API_KEY` | §6, §8, §9, §10 |
| Simulator: GBM, ~500ms ticks, correlated moves, random 2-5% events, realistic seeds | §8 |
| Massive: REST polling (not WebSocket), configurable interval, 15s default | §9 |
| One in-memory cache: latest price, previous price, timestamp, **session open** | §4, §5 |
| SSE `GET /api/stream/prices`: `retry: 1000` first, then all tickers every ~500ms when changed | §11 |
| Tracked tickers = watchlist ∪ open positions | §13.3 |
| Tickers uppercase, `^[A-Z.]{1,10}$`; simulator invents prices for unknown symbols | §7, §8 |
| Trades fill at the cached price; no price → "no price available for TICKER" | §13.4 |
| Prices rounded to 2 decimals; SSE timestamps are Unix seconds | §5, §11 |

Non-goals: price history storage, order books, WebSocket streaming, per-user caches.

---

## 2. Architecture

```
                       create_market_data_source(cache)
                         reads MASSIVE_API_KEY at startup
                                     │
                ┌────────────────────┴────────────────────┐
                │                                         │
       SimulatorDataSource                        MassiveDataSource
       GBMSimulator.step() every 0.5s             "snapshot" mode: 1 REST call / 15s
       (asyncio task, no I/O)                     "eod" mode (free key): grouped daily / 1h
                │                                 (sync client via asyncio.to_thread)
                │                                         │
                └──────────────► PriceCache ◄─────────────┘
                     {ticker: PriceUpdate}  +  version counter
                     (price, previous_price, session_open, timestamp)
                                     │
          ┌──────────────────────────┼───────────────────────────┐
          │                          │                           │
  GET /api/stream/prices     GET /api/portfolio,          POST /api/portfolio/trade,
  (SSE, polls version        GET /api/watchlist,          POST /api/chat (trade fills)
   every 0.5s)               chat portfolio context
```

Rules:

1. **Producers write, consumers read.** Only the active source writes to the cache. No route ever
   calls a source to get a price.
2. **The app decides which tickers; the source keeps them priced.** The app calls
   `add_ticker`/`remove_ticker` according to watchlist ∪ positions (§13.3). Sources never touch the
   database.
3. **Sources never crash.** A failing tick or poll is logged and retried next cycle.
4. **The cache is the only shared state.** It is thread-safe because the Massive client does its
   HTTP work in a worker thread.

Concurrency model: everything runs on the single uvicorn event loop. The simulator loop and SSE
generators are asyncio tasks. The only other thread is the `asyncio.to_thread` worker the Massive
source uses for blocking HTTP calls; it writes to the cache only after returning to the loop (the
cache lock makes even direct thread writes safe).

---

## 3. File Layout and Public API

```
backend/app/market/
├── __init__.py         # public exports (§12)
├── models.py           # PriceUpdate (§4)
├── cache.py            # PriceCache (§5)
├── interface.py        # MarketDataSource ABC (§6)
├── tickers.py          # normalize_ticker, TICKER_PATTERN (§7)  ← new
├── seed_prices.py      # seeds, GBM params, correlation groups (§8.1)
├── simulator.py        # GBMSimulator, SimulatorDataSource (§8)
├── massive_client.py   # MassiveDataSource + snapshot helpers (§9)
├── factory.py          # create_market_data_source (§10)
└── stream.py           # create_stream_router, price_events (§11)
```

Downstream code imports only from the package:

```python
from app.market import (
    PriceCache,                 # the shared store
    PriceUpdate,                # what the store holds
    MarketDataSource,           # type for app.state.market_source
    create_market_data_source,  # startup
    create_stream_router,       # SSE route
    normalize_ticker,           # every API entry point that takes a ticker
)
```

---

## 4. Data Model — `models.py`

One immutable record per ticker. The cache creates them; consumers read them. Adds `session_open`
and `session_change_percent` to the current model (PLAN.md §6).

```python
# backend/app/market/models.py
"""Data models for market data."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


def _pct(new: float, base: float) -> float:
    """Percent change from base to new, 4 decimals; 0.0 if base is 0."""
    if base == 0:
        return 0.0
    return round((new - base) / base * 100, 4)


@dataclass(frozen=True, slots=True)
class PriceUpdate:
    """Immutable snapshot of a single ticker's price at a point in time."""

    ticker: str
    price: float
    previous_price: float
    session_open: float
    timestamp: float = field(default_factory=time.time)  # Unix seconds

    @property
    def change(self) -> float:
        """Absolute change from the previous update."""
        return round(self.price - self.previous_price, 4)

    @property
    def change_percent(self) -> float:
        """Percent change from the previous update."""
        return _pct(self.price, self.previous_price)

    @property
    def direction(self) -> str:
        """'up', 'down' or 'flat' relative to the previous update."""
        if self.price > self.previous_price:
            return "up"
        if self.price < self.previous_price:
            return "down"
        return "flat"

    @property
    def session_change_percent(self) -> float:
        """Percent change since the first price the backend saw for this ticker."""
        return _pct(self.price, self.session_open)

    def to_dict(self) -> dict:
        """Serialize for JSON / SSE. Keys match PLAN.md §6 exactly."""
        return {
            "ticker": self.ticker,
            "price": self.price,
            "previous_price": self.previous_price,
            "timestamp": self.timestamp,
            "change": self.change,
            "change_percent": self.change_percent,
            "direction": self.direction,
            "session_open": self.session_open,
            "session_change_percent": self.session_change_percent,
        }
```

Field semantics:

| Field | Relative to | Drives |
|---|---|---|
| `previous_price`, `change`, `change_percent`, `direction` | the previous cache update for this ticker | the green/red price flash |
| `session_open`, `session_change_percent` | first price seen since backend start (simulator: seed price; Massive: first polled price) | watchlist "change %" |
| `timestamp` | Unix seconds of the price (Massive: last trade time; simulator: now) | sparkline/chart x-axis |

On the first update for a ticker: `previous_price == session_open == price`, `direction == "flat"`.

Example:

```python
>>> u = PriceUpdate("AAPL", price=190.5, previous_price=190.42, session_open=190.0, timestamp=1765400000.12)
>>> u.direction, u.change, u.change_percent, u.session_change_percent
('up', 0.08, 0.042, 0.2632)
```

Derived values are properties (not stored) so they can never disagree with `price`; they cost
nanoseconds and are only computed when serialized.

---

## 5. Price Cache — `cache.py`

```python
# backend/app/market/cache.py
"""Thread-safe in-memory price cache."""

from __future__ import annotations

import time
from threading import Lock

from .models import PriceUpdate


class PriceCache:
    """Latest price per ticker. Written by one data source, read by everyone else.

    `version` increases on every write (update or remove) so the SSE endpoint can tell
    cheaply whether anything changed since its last push.
    """

    def __init__(self) -> None:
        self._prices: dict[str, PriceUpdate] = {}
        self._lock = Lock()
        self._version = 0

    def update(self, ticker: str, price: float, timestamp: float | None = None) -> PriceUpdate:
        """Store a new price; previous_price and session_open come from the prior entry."""
        price = round(price, 2)
        with self._lock:
            prev = self._prices.get(ticker)
            update = PriceUpdate(
                ticker=ticker,
                price=price,
                previous_price=prev.price if prev else price,
                session_open=prev.session_open if prev else price,
                timestamp=timestamp or time.time(),
            )
            self._prices[ticker] = update
            self._version += 1
            return update

    def get(self, ticker: str) -> PriceUpdate | None:
        """Latest update for a ticker, or None if it has no price yet."""
        with self._lock:
            return self._prices.get(ticker)

    def get_price(self, ticker: str) -> float | None:
        """Latest price for a ticker, or None."""
        update = self.get(ticker)
        return update.price if update else None

    def get_all(self) -> dict[str, PriceUpdate]:
        """Shallow copy of all entries (PriceUpdate is immutable, so this is safe to iterate)."""
        with self._lock:
            return dict(self._prices)

    def remove(self, ticker: str) -> None:
        """Drop a ticker (and its session_open). Bumps version so SSE pushes the new set."""
        with self._lock:
            if self._prices.pop(ticker, None) is not None:
                self._version += 1

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def __len__(self) -> int:
        with self._lock:
            return len(self._prices)

    def __contains__(self, ticker: str) -> bool:
        with self._lock:
            return ticker in self._prices
```

Design notes:

- **Rounding happens here**, once, for every source. Sources may hand over full-precision floats.
- **`session_open` is carried forward** from the previous entry. Removing a ticker forgets it; if
  the ticker is added again later its session restarts at the next price. This is intentional and
  simple (PLAN.md defines session open as "first price the cache saw").
- **`remove()` bumps the version** (the current code does not). Otherwise, with a slow source
  (Massive EOD mode updates hourly), a removed ticker would linger in clients until the next poll.
- **Why a version counter instead of an asyncio.Event/queue?** Any number of SSE clients can poll
  one integer with zero bookkeeping; no per-client queues, no fan-out, no back-pressure. A write
  every 500ms and a read every 500ms per client is negligible.
- `timestamp or time.time()`: a source that has no real timestamp passes `None`.

Usage:

```python
cache = PriceCache()
cache.update("AAPL", 190.0)               # first: previous=open=190.0, flat
u = cache.update("AAPL", 190.456)         # stored as 190.46
assert (u.previous_price, u.session_open, u.direction) == (190.0, 190.0, "up")
cache.get_price("MSFT")                   # None -> trade route returns 400
```

---

## 6. Unified Interface — `interface.py`

```python
# backend/app/market/interface.py
"""Abstract interface for market data sources."""

from __future__ import annotations

from abc import ABC, abstractmethod


class MarketDataSource(ABC):
    """Produces prices for a set of tickers into a PriceCache on its own schedule.

    Downstream code never asks a source for a price; it reads the PriceCache.

    Contract (both implementations):
      - Tickers passed in are already normalized (app.market.normalize_ticker).
        Sources do not validate.
      - start() writes an initial price for every ticker it can before returning,
        so the first SSE event and the first trade have data.
      - A failing step/poll is logged and retried next cycle; the task never dies.
      - remove_ticker() always removes the ticker from the cache.

    Lifecycle:
        source = create_market_data_source(cache)
        await source.start(["AAPL", "GOOGL"])
        await source.add_ticker("PYPL")
        await source.remove_ticker("GOOGL")
        await source.stop()
    """

    @abstractmethod
    async def start(self, tickers: list[str]) -> None:
        """Start the background task. Call once."""

    @abstractmethod
    async def stop(self) -> None:
        """Cancel the background task. Safe to call more than once."""

    @abstractmethod
    async def add_ticker(self, ticker: str) -> None:
        """Track a ticker (no-op if already tracked) and price it as soon as possible."""

    @abstractmethod
    async def remove_ticker(self, ticker: str) -> None:
        """Stop tracking a ticker and remove it from the cache (no-op if not tracked)."""

    @abstractmethod
    def get_tickers(self) -> list[str]:
        """Currently tracked tickers."""
```

How soon `add_ticker` produces a price:

| Source | After `await add_ticker("PYPL")` returns |
|---|---|
| Simulator | priced (seed price or invented $50-$300) |
| Massive, snapshot mode | priced if the symbol exists (one immediate single-ticker fetch, §9.4) |
| Massive, EOD mode | priced if the symbol is in the last daily summary (already in memory) |

This matters for the chat flow (PLAN.md §9): "watchlist changes first, then trades", so a ticker
the LLM adds in the same response can be traded immediately.

Why the source writes to the cache instead of returning prices: the two sources run on very
different clocks (0.5s vs 15s vs 1h). Pushing into one cache means consumers have one read path
and never wait on I/O.

---

## 7. Ticker Normalization — `tickers.py`

New module. One function used by every entry point that accepts a ticker (watchlist routes, trade
route, chat actions). Sources assume normalized input.

```python
# backend/app/market/tickers.py
"""Ticker symbol normalization and validation."""

from __future__ import annotations

import re

TICKER_PATTERN = re.compile(r"^[A-Z.]{1,10}$")


def normalize_ticker(raw: str) -> str:
    """Strip and uppercase a ticker; raise ValueError if it is not 1-10 letters or dots."""
    ticker = (raw or "").strip().upper()
    if not TICKER_PATTERN.fullmatch(ticker):
        raise ValueError(f"invalid ticker: {raw!r}")
    return ticker
```

```python
normalize_ticker(" aapl ")   # "AAPL"
normalize_ticker("brk.b")    # "BRK.B"
normalize_ticker("AAPL1")    # ValueError -> route returns 400 {"detail": "invalid ticker: 'AAPL1'"}
normalize_ticker("")         # ValueError
```

---

## 8. Simulator

### 8.1 `seed_prices.py` (unchanged)

All tunable numbers live here so `simulator.py` has no magic constants. Current content stays:

```python
# backend/app/market/seed_prices.py  (existing, unchanged — abbreviated)
SEED_PRICES: dict[str, float] = {
    "AAPL": 190.00, "GOOGL": 175.00, "MSFT": 420.00, "AMZN": 185.00, "TSLA": 250.00,
    "NVDA": 800.00, "META": 500.00, "JPM": 195.00, "V": 280.00, "NFLX": 600.00,
}

TICKER_PARAMS: dict[str, dict[str, float]] = {
    "AAPL": {"sigma": 0.22, "mu": 0.05}, "GOOGL": {"sigma": 0.25, "mu": 0.05},
    "MSFT": {"sigma": 0.20, "mu": 0.05}, "AMZN": {"sigma": 0.28, "mu": 0.05},
    "TSLA": {"sigma": 0.50, "mu": 0.03}, "NVDA": {"sigma": 0.40, "mu": 0.08},
    "META": {"sigma": 0.30, "mu": 0.05}, "JPM": {"sigma": 0.18, "mu": 0.04},
    "V": {"sigma": 0.17, "mu": 0.04},    "NFLX": {"sigma": 0.35, "mu": 0.05},
}
DEFAULT_PARAMS: dict[str, float] = {"sigma": 0.25, "mu": 0.05}   # any unknown ticker

CORRELATION_GROUPS: dict[str, set[str]] = {
    "tech": {"AAPL", "GOOGL", "MSFT", "AMZN", "META", "NVDA", "NFLX"},
    "finance": {"JPM", "V"},
}
INTRA_TECH_CORR = 0.6
INTRA_FINANCE_CORR = 0.5
CROSS_GROUP_CORR = 0.3   # cross-sector and unknown tickers
TSLA_CORR = 0.3          # TSLA with anything
```

### 8.2 The math (summary of `MARKET_SIMULATOR.md`)

Per tick, each price is multiplied by a lognormal factor (geometric Brownian motion):

```
S(t+dt) = S(t) · exp((μ − σ²/2)·dt + σ·√dt·Z)
dt      = 0.5 s / (252 days · 6.5 h · 3600 s) ≈ 8.48e-8 of a trading year
```

- `Z` is a vector of standard normals made correlated with a Cholesky factor `L` of the
  sector correlation matrix `C`: `z = L @ standard_normal(n)`. The block structure (common factor
  0.3, tech 0.6, finance 0.5) is always positive definite, so `cholesky` never fails.
- Events: each ticker, each tick, with probability 0.001: `price *= 1 ± U(0.02, 0.05)`.
  With 10 tickers at 2 ticks/s that is roughly one visible jump every 50 seconds.
- Resulting moves: about 1 cent per tick for AAPL (σ=0.22), ~0.5%/hour; prices never go negative.
- The simulator keeps **full-precision** internal prices; only the cache rounds, so rounding never
  compounds.

### 8.3 `simulator.py`

Two classes: `GBMSimulator` is pure synchronous math (trivial to unit test);
`SimulatorDataSource` owns the asyncio task and the cache writes. The only change from the current
code is an injectable `numpy.random.Generator` used for **all** randomness (normals, events,
invented prices), so tests are deterministic with one seed.

```python
# backend/app/market/simulator.py
"""GBM-based market simulator (default market data source)."""

from __future__ import annotations

import asyncio
import logging
import math

import numpy as np

from .cache import PriceCache
from .interface import MarketDataSource
from .seed_prices import (
    CORRELATION_GROUPS,
    CROSS_GROUP_CORR,
    DEFAULT_PARAMS,
    INTRA_FINANCE_CORR,
    INTRA_TECH_CORR,
    SEED_PRICES,
    TICKER_PARAMS,
    TSLA_CORR,
)

logger = logging.getLogger(__name__)

TRADING_SECONDS_PER_YEAR = 252 * 6.5 * 3600  # 5,896,800


class GBMSimulator:
    """Correlated geometric Brownian motion for a dynamic set of tickers.

        S(t+dt) = S(t) * exp((mu - sigma^2/2) * dt + sigma * sqrt(dt) * Z)
    """

    DEFAULT_DT = 0.5 / TRADING_SECONDS_PER_YEAR  # one 500ms tick, ~8.48e-8

    def __init__(
        self,
        tickers: list[str],
        dt: float = DEFAULT_DT,
        event_probability: float = 0.001,
        rng: np.random.Generator | None = None,
    ) -> None:
        self._dt = dt
        self._sqrt_dt = math.sqrt(dt)
        self._event_prob = event_probability
        self._rng = rng or np.random.default_rng()
        self._tickers: list[str] = []
        self._prices: dict[str, float] = {}
        self._params: dict[str, dict[str, float]] = {}
        self._cholesky: np.ndarray | None = None
        for ticker in tickers:
            self._add_ticker_internal(ticker)
        self._rebuild_cholesky()

    # --- Public API ---

    def step(self) -> dict[str, float]:
        """Advance every ticker one tick. Returns {ticker: price rounded to 2 decimals}."""
        n = len(self._tickers)
        if n == 0:
            return {}
        z = self._rng.standard_normal(n)
        if self._cholesky is not None:
            z = self._cholesky @ z
        events = self._rng.random(n) < self._event_prob

        result: dict[str, float] = {}
        for i, ticker in enumerate(self._tickers):
            mu = self._params[ticker]["mu"]
            sigma = self._params[ticker]["sigma"]
            price = self._prices[ticker] * math.exp(
                (mu - 0.5 * sigma**2) * self._dt + sigma * self._sqrt_dt * z[i]
            )
            if events[i]:
                shock = self._rng.uniform(0.02, 0.05) * self._rng.choice((-1.0, 1.0))
                price *= 1 + shock
                logger.debug("Simulator event on %s: %+.1f%%", ticker, shock * 100)
            self._prices[ticker] = price
            result[ticker] = round(price, 2)
        return result

    def add_ticker(self, ticker: str) -> None:
        """Add a ticker (no-op if present) and rebuild the correlation factor."""
        if ticker in self._prices:
            return
        self._add_ticker_internal(ticker)
        self._rebuild_cholesky()

    def remove_ticker(self, ticker: str) -> None:
        """Remove a ticker (no-op if absent) and rebuild the correlation factor."""
        if ticker not in self._prices:
            return
        self._tickers.remove(ticker)
        del self._prices[ticker]
        del self._params[ticker]
        self._rebuild_cholesky()

    def get_price(self, ticker: str) -> float | None:
        return self._prices.get(ticker)

    def get_tickers(self) -> list[str]:
        return list(self._tickers)

    # --- Internals ---

    def _add_ticker_internal(self, ticker: str) -> None:
        if ticker in self._prices:
            return
        self._tickers.append(ticker)
        seed = SEED_PRICES.get(ticker)
        self._prices[ticker] = seed if seed is not None else float(self._rng.uniform(50.0, 300.0))
        self._params[ticker] = dict(TICKER_PARAMS.get(ticker, DEFAULT_PARAMS))

    def _rebuild_cholesky(self) -> None:
        """O(n^3) but n is tens of tickers, so it is instant."""
        n = len(self._tickers)
        if n <= 1:
            self._cholesky = None
            return
        corr = np.eye(n)
        for i in range(n):
            for j in range(i + 1, n):
                rho = self._pairwise_correlation(self._tickers[i], self._tickers[j])
                corr[i, j] = corr[j, i] = rho
        self._cholesky = np.linalg.cholesky(corr)

    @staticmethod
    def _pairwise_correlation(t1: str, t2: str) -> float:
        tech, finance = CORRELATION_GROUPS["tech"], CORRELATION_GROUPS["finance"]
        if t1 == "TSLA" or t2 == "TSLA":
            return TSLA_CORR
        if t1 in tech and t2 in tech:
            return INTRA_TECH_CORR
        if t1 in finance and t2 in finance:
            return INTRA_FINANCE_CORR
        return CROSS_GROUP_CORR


class SimulatorDataSource(MarketDataSource):
    """MarketDataSource that steps a GBMSimulator every `update_interval` seconds."""

    def __init__(
        self,
        price_cache: PriceCache,
        update_interval: float = 0.5,
        event_probability: float = 0.001,
        rng: np.random.Generator | None = None,
    ) -> None:
        self._cache = price_cache
        self._interval = update_interval
        self._event_prob = event_probability
        self._rng = rng
        self._sim: GBMSimulator | None = None
        self._task: asyncio.Task | None = None

    async def start(self, tickers: list[str]) -> None:
        self._sim = GBMSimulator(tickers, event_probability=self._event_prob, rng=self._rng)
        for ticker in self._sim.get_tickers():   # seed prices become session_open
            self._cache.update(ticker, self._sim.get_price(ticker))
        self._task = asyncio.create_task(self._run_loop(), name="simulator-loop")
        logger.info("Simulator started with %d tickers", len(tickers))

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def add_ticker(self, ticker: str) -> None:
        if self._sim is None or ticker in self._sim.get_tickers():
            return
        self._sim.add_ticker(ticker)
        self._cache.update(ticker, self._sim.get_price(ticker))  # tradable immediately
        logger.info("Simulator: added %s", ticker)

    async def remove_ticker(self, ticker: str) -> None:
        if self._sim is not None:
            self._sim.remove_ticker(ticker)
        self._cache.remove(ticker)

    def get_tickers(self) -> list[str]:
        return self._sim.get_tickers() if self._sim else []

    async def _run_loop(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            try:
                for ticker, price in self._sim.step().items():
                    self._cache.update(ticker, price)
            except Exception:
                logger.exception("Simulator step failed")
```

Notes:

- The loop **sleeps first**: `start()` already wrote the seed prices, so the first stepped price
  arrives one interval later and the very first SSE event shows `session_change_percent == 0`.
- `step()` and `add_ticker`/`remove_ticker` all run on the event loop, so they never interleave
  mid-step; no locking needed inside the simulator.
- `add_ticker` on an already-tracked ticker does **not** re-write the cache (which would reset the
  flash to "flat" for one tick).
- Vectorizing the event draw (`self._rng.random(n)`) keeps randomness to two numpy calls per tick.

Per-tick data flow:

```
asyncio.sleep(0.5) → GBMSimulator.step()
  → rng.standard_normal(n) → L @ z → n GBM multiplies (+ rare jump)
  → PriceCache.update() per ticker (round, previous_price, session_open carried, version += 1)
  → each SSE generator sees a new version within 0.5s → one event with all tickers
```

---

## 9. Massive API Source — `massive_client.py`

API facts (endpoints, plans, field units) are in `MASSIVE_API.md`. Key facts that shape the code:

- The `massive` client (`RESTClient`) is **synchronous** (urllib3) → call it through
  `asyncio.to_thread`. It retries 429/5xx three times by default; non-200 responses raise
  `massive.exceptions.BadResponse(<body>)`.
- **Free (Basic) keys cannot call the snapshot endpoint**: HTTP 403 with
  `"status": "NOT_AUTHORIZED"` in the body. They can call grouped daily (end-of-day) bars.
- Snapshot `lastTrade.t` is **nanoseconds** and is exposed as `LastTrade.sip_timestamp`.
  `LastTrade` has **no** `timestamp` attribute (the current code reads it and therefore never
  writes a single real price — §15 #1).
- Snapshot fields can be empty right after the daily reset → price fallback chain.
- `get_snapshot_all(tickers=[])` means **the whole market** (10,000+ tickers) → never call it with
  an empty list.
- Unknown symbols are silently absent from the response.

### 9.1 Modes

Chosen automatically: try snapshot; on `NOT_AUTHORIZED`, switch to EOD for the rest of the run.

| Mode | Key | Request per poll | Interval | Price written |
|---|---|---|---|---|
| `snapshot` | Starter plan or higher | `GET /v2/snapshot/locale/us/markets/stocks/tickers?tickers=A,B,…` (1 call) | `poll_interval`, default 15s | last trade (15-min delayed below Advanced) |
| `eod` | free Basic | `GET /v2/aggs/grouped/locale/us/market/stocks/{date}` (1 call, up to 5 to find the latest trading day) | `eod_interval`, default 3600s | latest daily close |

EOD mode fetches closes for the **whole market** in one call and keeps them in memory, so a ticker
added later is priced instantly with zero extra requests. Request budget: ≤5 per hour, far inside
the free 5/minute.

### 9.2 Example responses (what the helpers parse)

Snapshot entry (trimmed):

```json
{"ticker": "AAPL", "updated": 1765400000123456789,
 "day": {"o": 189.1, "c": 190.4}, "prevDay": {"c": 189.17},
 "min": {"c": 190.45, "t": 1765399980000},
 "lastTrade": {"p": 190.5, "s": 100, "t": 1765400000123456789}}
```

→ `cache.update("AAPL", 190.5, timestamp=1765400000.1234567)`.

Just after the 9:00 PM ET reset (no `lastTrade`, `min`, or `day` yet):

```json
{"ticker": "AAPL", "updated": 0, "prevDay": {"c": 189.17}}
```

→ `cache.update("AAPL", 189.17, timestamp=None)` (cache uses now).

Free key calling the snapshot:

```
BadResponse('{"status":"NOT_AUTHORIZED","request_id":"…","message":"You are not entitled to this data. …"}')
```

→ switch to EOD mode.

Grouped daily:

```json
{"status": "OK", "resultsCount": 10950,
 "results": [{"T": "AAPL", "o": 189.1, "h": 191.0, "l": 188.7, "c": 190.4, "t": 1765400400000}]}
```

→ `{"AAPL": 190.4, ...}`; weekends/holidays return `resultsCount: 0` → walk back one day.

### 9.3 Code

```python
# backend/app/market/massive_client.py
"""Massive (formerly Polygon.io) REST poller."""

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


# --- Pure helpers (no I/O; unit-tested with TickerSnapshot.from_dict) ---


def snapshot_price(snap: TickerSnapshot) -> float | None:
    """Best available current price: last trade -> minute close -> day close -> prev close."""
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
    """Close for every US stock on the most recent trading day that has data (blocking)."""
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
    """MarketDataSource backed by the Massive REST API (snapshot or end-of-day mode)."""

    def __init__(
        self,
        api_key: str,
        price_cache: PriceCache,
        poll_interval: float = 15.0,
        eod_interval: float = 3600.0,
        client: RESTClient | None = None,
    ) -> None:
        self._client = client or RESTClient(api_key=api_key)  # no network I/O here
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
        self._tickers = list(dict.fromkeys(tickers))  # dedupe, keep order
        await self._poll_once()                        # detect mode, fill the cache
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

    async def add_ticker(self, ticker: str) -> None:
        if ticker in self._tickers:
            return
        self._tickers.append(ticker)
        if self._mode == "eod":
            close = self._eod_closes.get(ticker)
            if close:
                self._cache.update(ticker, close)
        else:
            await self._poll_once([ticker])  # price it now; don't wait up to 15s

    async def remove_ticker(self, ticker: str) -> None:
        self._tickers = [t for t in self._tickers if t != ticker]
        self._cache.remove(ticker)

    def get_tickers(self) -> list[str]:
        return list(self._tickers)

    # --- Internals ---

    async def _poll_loop(self) -> None:
        while True:
            interval = self._eod_interval if self._mode == "eod" else self._poll_interval
            await asyncio.sleep(interval)
            await self._poll_once()

    async def _poll_once(self, tickers: list[str] | None = None) -> None:
        """One poll of `tickers` (default: all tracked). Never raises."""
        tickers = list(self._tickers) if tickers is None else tickers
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
            # 401 bad key, 429 after retries, network errors: try again next cycle.
            logger.error("Massive poll failed: %s", e)

    async def _poll_snapshot(self, tickers: list[str]) -> None:
        snaps = await asyncio.to_thread(
            self._client.get_snapshot_all, SnapshotMarketType.STOCKS, tickers=tickers
        )
        written = 0
        for snap in snaps:
            # Skip tickers removed while the request was in flight.
            if snap.ticker not in self._tickers:
                continue
            price = snapshot_price(snap)
            if price:
                self._cache.update(snap.ticker, price, snapshot_timestamp(snap))
                written += 1
        logger.debug("Massive snapshot: %d/%d tickers priced", written, len(tickers))

    async def _poll_eod(self) -> None:
        closes = await asyncio.to_thread(latest_daily_closes, self._client)
        if not closes:
            logger.warning("Massive: no daily summary found in the last 5 days")
            return
        self._eod_closes = closes
        for ticker in self._tickers:
            if ticker in closes:
                self._cache.update(ticker, closes[ticker])
```

### 9.4 Behavior notes

- **Mode detection costs nothing extra**: the first snapshot attempt doubles as the probe; the
  switch happens inside the first `_poll_once()` in `start()`, so the cache is filled with EOD
  closes before `start()` returns.
- **Immediate pricing on add (snapshot mode)**: `add_ticker` makes one snapshot call for just that
  ticker. Paid plans have no request limit, so this is free; it makes "add PYPL and buy 5" in one
  chat message work. An unknown symbol just stays unpriced (the trade then fails with "no price
  available for ZZZZ").
- **Flat updates**: with 15-minute-delayed data or a closed market, consecutive polls often return
  the same price. The cache still records the update with `direction == "flat"` — correct, no flash.
  In EOD mode the price changes at most once a day.
- **Removal race guard**: the snapshot request runs in a worker thread; if the user removes a
  ticker meanwhile, its result is dropped instead of resurrecting the cache entry.
- **No `.upper()` in the source** (the current code has it): normalization is the API layer's job
  (§7), and doing it in only one source made them inconsistent.
- The `client` constructor argument exists for tests (inject a `MagicMock`); production passes
  only `api_key`.
- Out of scope: Massive WebSockets (real-time needs the Advanced plan; PLAN.md specifies REST).

---

## 10. Factory — `factory.py`

Unchanged in behavior.

```python
# backend/app/market/factory.py
"""Selects the market data source from the environment."""

from __future__ import annotations

import logging
import os

from .cache import PriceCache
from .interface import MarketDataSource
from .massive_client import MassiveDataSource
from .simulator import SimulatorDataSource

logger = logging.getLogger(__name__)


def create_market_data_source(price_cache: PriceCache) -> MarketDataSource:
    """MassiveDataSource if MASSIVE_API_KEY is set and non-blank, else SimulatorDataSource.

    Returns an unstarted source; the caller must `await source.start(tickers)`.
    """
    api_key = os.environ.get("MASSIVE_API_KEY", "").strip()
    if api_key:
        logger.info("Market data source: Massive API")
        return MassiveDataSource(api_key=api_key, price_cache=price_cache)
    logger.info("Market data source: GBM simulator")
    return SimulatorDataSource(price_cache=price_cache)
```

`.env` is loaded before this runs (Docker `--env-file`, or `python-dotenv` in local dev — the
backend's app entry point should call `load_dotenv(project_root / ".env")` once at import).

---

## 11. SSE Endpoint — `stream.py`

### 11.1 Wire format

```
HTTP/1.1 200 OK
content-type: text/event-stream
cache-control: no-cache
x-accel-buffering: no

retry: 1000

data: {"AAPL": {"ticker": "AAPL", "price": 190.5, "previous_price": 190.42, "timestamp": 1765400000.12, "change": 0.08, "change_percent": 0.042, "direction": "up", "session_open": 190.0, "session_change_percent": 0.2632}, "GOOGL": {...}, ...}

data: {...}

: keep-alive

```

- First frame: `retry: 1000` → EventSource reconnects 1s after a drop.
- Then every 0.5s, **if the cache version changed**, one unnamed `data:` event with **all** cached
  tickers keyed by symbol (the frontend's `onmessage` handler). Each event is the complete current
  state: a ticker missing from an event has been removed.
- If nothing changed for 15s (Massive EOD mode, empty watchlist), a `: keep-alive` comment line is
  sent so proxies and load balancers don't close the idle connection. EventSource ignores comments.
- A client that connects gets the full current state immediately (no waiting for the next tick).

### 11.2 Code

The current module creates a module-level `router` and registers the route on it inside the
factory, so calling the factory twice (tests, multiple apps) registers the route twice. The router
is now built inside the factory. The generator takes an `is_disconnected` callable instead of a
`Request`, so tests can drive it without an HTTP server.

```python
# backend/app/market/stream.py
"""SSE streaming endpoint for live price updates."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator, Awaitable, Callable

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from .cache import PriceCache

logger = logging.getLogger(__name__)

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",  # disable proxy buffering (nginx etc.)
}


def create_stream_router(
    price_cache: PriceCache, interval: float = 0.5, heartbeat: float = 15.0
) -> APIRouter:
    """Router with GET /api/stream/prices bound to `price_cache`."""
    router = APIRouter(prefix="/api/stream", tags=["streaming"])

    @router.get("/prices")
    async def stream_prices(request: Request) -> StreamingResponse:
        return StreamingResponse(
            price_events(price_cache, request.is_disconnected, interval, heartbeat),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    return router


def format_prices_event(price_cache: PriceCache) -> str | None:
    """One SSE `data:` frame with every cached ticker, or None if the cache is empty."""
    prices = price_cache.get_all()
    if not prices:
        return None
    payload = {ticker: update.to_dict() for ticker, update in prices.items()}
    return f"data: {json.dumps(payload, separators=(',', ':'))}\n\n"


async def price_events(
    price_cache: PriceCache,
    is_disconnected: Callable[[], Awaitable[bool]],
    interval: float = 0.5,
    heartbeat: float = 15.0,
) -> AsyncGenerator[str, None]:
    """Yield SSE frames until the client disconnects."""
    yield "retry: 1000\n\n"
    last_version = -1
    last_sent = time.monotonic()
    try:
        while not await is_disconnected():
            version = price_cache.version
            if version != last_version:
                last_version = version
                frame = format_prices_event(price_cache)
                if frame is not None:
                    yield frame
                    last_sent = time.monotonic()
            if time.monotonic() - last_sent >= heartbeat:
                yield ": keep-alive\n\n"
                last_sent = time.monotonic()
            await asyncio.sleep(interval)
    except asyncio.CancelledError:
        pass  # server shutdown or client gone
    logger.debug("SSE client disconnected")
```

Why poll a version every 0.5s rather than push on each write: the simulator writes 10+ updates per
tick (one per ticker); polling batches them into exactly one event per tick per client and keeps
the generator stateless apart from one integer.

Trying it by hand:

```bash
curl -N http://localhost:8000/api/stream/prices
```

Frontend side (for reference; owned by the frontend agent):

```ts
const es = new EventSource("/api/stream/prices");
es.onopen = () => setStatus("connected");
es.onerror = () => setStatus(es.readyState === EventSource.CLOSED ? "disconnected" : "reconnecting");
es.onmessage = (e) => {
  const prices: Record<string, PriceUpdate> = JSON.parse(e.data);
  // flash on direction, append price to sparkline buffer, update header totals
};
```

---

## 12. Package Exports — `__init__.py`

```python
# backend/app/market/__init__.py
"""Market data subsystem for FinAlly.

Public API:
    PriceUpdate               immutable price snapshot
    PriceCache                thread-safe latest-price store
    MarketDataSource          abstract source interface
    create_market_data_source factory (simulator or Massive, from MASSIVE_API_KEY)
    create_stream_router      FastAPI router for GET /api/stream/prices
    normalize_ticker          uppercase + validate a ticker (ValueError if invalid)
"""

from .cache import PriceCache
from .factory import create_market_data_source
from .interface import MarketDataSource
from .models import PriceUpdate
from .stream import create_stream_router
from .tickers import TICKER_PATTERN, normalize_ticker

__all__ = [
    "TICKER_PATTERN",
    "MarketDataSource",
    "PriceCache",
    "PriceUpdate",
    "create_market_data_source",
    "create_stream_router",
    "normalize_ticker",
]
```

---

## 13. Integration with the Rest of the Backend

These pieces live outside `app/market/` (the backend agent owns their exact location); they are
specified here because they define how market data is used.

### 13.1 App factory and lifespan (`app/main.py`)

The cache and source are created when the app is built (cheap, no I/O), started in the lifespan
after the database is initialized, and stopped on shutdown. The SSE router can then be included
normally because the cache already exists.

```python
# backend/app/main.py (market-data-relevant parts)
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.market import PriceCache, create_market_data_source, create_stream_router

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")  # no-op in Docker where --env-file already set the vars


def create_app() -> FastAPI:
    cache = PriceCache()
    source = create_market_data_source(cache)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.init()                                          # create tables, seed defaults
        await source.start(sorted(db.tracked_tickers()))   # watchlist ∪ positions
        snapshots = asyncio.create_task(record_snapshots_forever(cache, every=30))
        yield
        snapshots.cancel()
        await source.stop()

    app = FastAPI(title="FinAlly", lifespan=lifespan)
    app.state.price_cache = cache
    app.state.market_source = source

    app.include_router(create_stream_router(cache))
    # app.include_router(portfolio_router); watchlist_router; chat_router; health_router
    static_dir = Path(__file__).resolve().parents[1] / "static"
    if static_dir.exists():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")  # last
    return app


app = create_app()
```

### 13.2 Dependencies for routes

```python
# backend/app/deps.py
from fastapi import Request

from app.market import MarketDataSource, PriceCache


def get_price_cache(request: Request) -> PriceCache:
    return request.app.state.price_cache


def get_market_source(request: Request) -> MarketDataSource:
    return request.app.state.market_source
```

```python
@router.get("/api/watchlist")
def list_watchlist(cache: PriceCache = Depends(get_price_cache)):
    rows = []
    for ticker in db.watchlist_tickers():          # in order added
        u = cache.get(ticker)
        rows.append({
            "ticker": ticker,
            "price": u.price if u else None,
            "session_change_percent": round(u.session_change_percent, 2) if u else None,
        })
    return rows
```

### 13.3 Tracked tickers = watchlist ∪ positions

The only module that calls `add_ticker`/`remove_ticker`. It needs the database, so it lives in the
app layer, not in `app/market/`.

```python
# backend/app/services/tracking.py
"""Keep the market data source tracking exactly watchlist ∪ open positions."""

import sqlite3

from app.db import USER_ID
from app.market import MarketDataSource


def tracked_tickers(conn: sqlite3.Connection) -> set[str]:
    """All tickers that need prices: on the watchlist or held."""
    rows = conn.execute(
        "SELECT ticker FROM watchlist WHERE user_id = ? "
        "UNION SELECT ticker FROM positions WHERE user_id = ?",
        (USER_ID, USER_ID),
    ).fetchall()
    return {r[0] for r in rows}


def ticker_in_use(conn: sqlite3.Connection, ticker: str) -> bool:
    """True if the ticker is still watched or held."""
    row = conn.execute(
        "SELECT 1 FROM watchlist WHERE user_id = ? AND ticker = ? "
        "UNION SELECT 1 FROM positions WHERE user_id = ? AND ticker = ? LIMIT 1",
        (USER_ID, ticker, USER_ID, ticker),
    ).fetchone()
    return row is not None


async def track(source: MarketDataSource, ticker: str) -> None:
    """Ensure the source prices this ticker (no-op if already tracked)."""
    await source.add_ticker(ticker)


async def untrack_if_unused(
    source: MarketDataSource, conn: sqlite3.Connection, ticker: str
) -> None:
    """Stop pricing a ticker unless it is still watched or held. Call after the DB change."""
    if not ticker_in_use(conn, ticker):
        await source.remove_ticker(ticker)
```

When to call:

| Event | Call (after the DB commit) |
|---|---|
| Startup | `source.start(sorted(tracked_tickers(conn)))` |
| `POST /api/watchlist` | `await track(source, ticker)` |
| `DELETE /api/watchlist/{ticker}` | `await untrack_if_unused(source, conn, ticker)` |
| Buy | `await track(source, ticker)` (already tracked — it had a price — but harmless) |
| Sell that deletes the position row | `await untrack_if_unused(source, conn, ticker)` |
| Chat actions | same functions, through the shared watchlist/trade service functions |

Example: user holds TSLA and removes it from the watchlist → `ticker_in_use` is true (position
row) → TSLA keeps streaming, so the positions table and heatmap stay live. Later they sell all TSLA
→ position row deleted → not on the watchlist → `remove_ticker("TSLA")` → it disappears from SSE.

### 13.4 Trade execution reads the cache

```python
# backend/app/services/trading.py (market-data-relevant part)
class TradeError(ValueError):
    """Validation failure; routes map it to 400, chat maps it to status="error"."""


async def execute_trade(conn, cache: PriceCache, source: MarketDataSource,
                        raw_ticker: str, side: str, quantity: float) -> dict:
    try:
        ticker = normalize_ticker(raw_ticker)
    except ValueError as e:
        raise TradeError(str(e)) from e
    quantity = round(quantity, 4)
    if quantity <= 0:
        raise TradeError("quantity must be greater than 0")

    price = cache.get_price(ticker)            # the fill price: whatever the cache holds now
    if price is None:
        raise TradeError(f"no price available for {ticker}")

    # ... validate cash/shares, write trade + position + cash in one transaction ...
    # ... record a portfolio snapshot ...
    if side == "buy":
        await track(source, ticker)
    elif position_deleted:
        await untrack_if_unused(source, conn, ticker)
    return {"ticker": ticker, "side": side, "quantity": quantity, "price": price, ...}
```

### 13.5 Portfolio valuation and chat context

```python
def current_prices(cache: PriceCache) -> dict[str, float]:
    return {t: u.price for t, u in cache.get_all().items()}

# GET /api/portfolio: missing price -> fall back to avg_cost (PLAN.md §8)
price = prices.get(pos.ticker, pos.avg_cost)
market_value = pos.quantity * price

# Chat system context: one line per watchlist ticker
f"{t}: ${u.price:.2f} ({u.session_change_percent:+.2f}% today)"
```

The 30-second portfolio snapshot task uses the same `current_prices(cache)`.

---

## 14. Testing

Framework: `pytest` + `pytest-asyncio` (`asyncio_mode = "auto"` is already set in
`pyproject.toml`). All tests are offline: Massive is exercised with real `massive` model objects
built by `from_dict` and a `MagicMock` client.

### 14.1 Models and cache

```python
# tests/market/test_models.py
from app.market.models import PriceUpdate


def test_to_dict_has_all_sse_fields():
    u = PriceUpdate("AAPL", 190.5, 190.42, 190.0, timestamp=1765400000.12)
    assert u.to_dict() == {
        "ticker": "AAPL", "price": 190.5, "previous_price": 190.42,
        "timestamp": 1765400000.12, "change": 0.08, "change_percent": 0.042,
        "direction": "up", "session_open": 190.0, "session_change_percent": 0.2632,
    }


def test_zero_base_is_safe():
    assert PriceUpdate("X", 1.0, 0.0, 0.0).change_percent == 0.0
```

```python
# tests/market/test_cache.py
from app.market.cache import PriceCache


def test_session_open_is_first_price_and_carried_forward():
    c = PriceCache()
    first = c.update("AAPL", 190.0)
    assert (first.previous_price, first.session_open, first.direction) == (190.0, 190.0, "flat")
    c.update("AAPL", 191.0)
    third = c.update("AAPL", 189.5)
    assert (third.previous_price, third.session_open, third.direction) == (191.0, 190.0, "down")


def test_remove_restarts_session_and_bumps_version():
    c = PriceCache()
    c.update("AAPL", 190.0)
    v = c.version
    c.remove("AAPL")
    assert c.version == v + 1 and "AAPL" not in c
    assert c.update("AAPL", 200.0).session_open == 200.0


def test_prices_rounded_to_cents():
    assert PriceCache().update("AAPL", 190.456).price == 190.46


def test_concurrent_writers():
    import threading
    c = PriceCache()
    def write(t):
        for i in range(1000):
            c.update(t, 100 + i)
    threads = [threading.Thread(target=write, args=(f"T{i}",)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert c.version == 8000 and len(c) == 8
```

### 14.2 Tickers

```python
import pytest

from app.market import normalize_ticker


@pytest.mark.parametrize("raw,expected", [("aapl", "AAPL"), (" brk.b ", "BRK.B"), ("V", "V")])
def test_valid(raw, expected):
    assert normalize_ticker(raw) == expected


@pytest.mark.parametrize("raw", ["", "  ", "AAPL1", "TOOLONGTICKER", "AA-PL", "$AAPL"])
def test_invalid(raw):
    with pytest.raises(ValueError):
        normalize_ticker(raw)
```

### 14.3 Simulator

```python
# tests/market/test_simulator.py
import math

import numpy as np

from app.market.seed_prices import SEED_PRICES
from app.market.simulator import GBMSimulator

DEFAULT = list(SEED_PRICES)


def test_deterministic_with_seed():
    a = GBMSimulator(DEFAULT, rng=np.random.default_rng(42))
    b = GBMSimulator(DEFAULT, rng=np.random.default_rng(42))
    assert [a.step() for _ in range(100)] == [b.step() for _ in range(100)]


def test_prices_stay_positive():
    sim = GBMSimulator(DEFAULT, dt=0.001, rng=np.random.default_rng(1))  # exaggerated dt
    for _ in range(10_000):
        assert all(p > 0 for p in sim.step().values())


def test_volatility_matches_sigma():
    sim = GBMSimulator(["AAPL"], event_probability=0.0, rng=np.random.default_rng(7))
    prev, rets = SEED_PRICES["AAPL"], []
    for _ in range(20_000):
        sim.step()
        p = sim.get_price("AAPL")             # full precision, not the rounded value
        rets.append(math.log(p / prev))
        prev = p
    expected = 0.22 * math.sqrt(GBMSimulator.DEFAULT_DT)
    assert abs(np.std(rets) / expected - 1) < 0.05


def test_tech_correlation_near_0_6():
    sim = GBMSimulator(["AAPL", "MSFT", "TSLA"], event_probability=0.0,
                       rng=np.random.default_rng(3))
    hist = {t: [sim.get_price(t)] for t in sim.get_tickers()}
    for _ in range(20_000):
        sim.step()
        for t in hist:
            hist[t].append(sim.get_price(t))
    r = {t: np.diff(np.log(v)) for t, v in hist.items()}
    assert abs(np.corrcoef(r["AAPL"], r["MSFT"])[0, 1] - 0.6) < 0.05
    assert abs(np.corrcoef(r["AAPL"], r["TSLA"])[0, 1] - 0.3) < 0.05


def test_events_move_at_least_2_percent():
    sim = GBMSimulator(["AAPL"], event_probability=1.0, rng=np.random.default_rng(0))
    before = sim.get_price("AAPL")
    sim.step()
    assert abs(sim.get_price("AAPL") / before - 1) >= 0.0199


def test_unknown_ticker_gets_plausible_price_and_full_universe_factorizes():
    sim = GBMSimulator(DEFAULT + ["ZZZZ"], rng=np.random.default_rng(5))
    assert 50 <= sim.get_price("ZZZZ") <= 300
    sim.remove_ticker("ZZZZ")
    sim.remove_ticker("ZZZZ")                 # idempotent
    assert "ZZZZ" not in sim.get_tickers()
```

```python
# tests/market/test_simulator_source.py
import asyncio

from app.market.cache import PriceCache
from app.market.simulator import SimulatorDataSource


async def test_lifecycle():
    cache = PriceCache()
    src = SimulatorDataSource(cache, update_interval=0.01)
    await src.start(["AAPL", "GOOGL"])
    assert cache.get_price("AAPL") == 190.0                # seed written before start returns
    v = cache.version
    await asyncio.sleep(0.05)
    assert cache.version > v                               # ticking

    await src.add_ticker("PYPL")
    assert cache.get_price("PYPL") is not None             # priced immediately
    await src.remove_ticker("GOOGL")
    assert "GOOGL" not in cache and "GOOGL" not in src.get_tickers()

    await src.stop()
    await src.stop()                                       # idempotent
    v = cache.version
    await asyncio.sleep(0.03)
    assert cache.version == v                              # no writes after stop
```

### 14.4 Massive

Build snapshots with `TickerSnapshot.from_dict` (not bare `MagicMock`s, which accept any attribute
and hid the `last_trade.timestamp` bug).

```python
# tests/market/test_massive.py
from datetime import date
from unittest.mock import MagicMock

from massive.exceptions import BadResponse
from massive.rest.models import GroupedDailyAgg, TickerSnapshot

from app.market.cache import PriceCache
from app.market.massive_client import (
    MassiveDataSource,
    latest_daily_closes,
    snapshot_price,
    snapshot_timestamp,
)

FULL = {"ticker": "AAPL", "updated": 1765400000123456789,
        "day": {"c": 190.4}, "prevDay": {"c": 189.17}, "min": {"c": 190.45},
        "lastTrade": {"p": 190.5, "t": 1765400000123456789}}
AFTER_RESET = {"ticker": "AAPL", "updated": 0, "prevDay": {"c": 189.17}}
NOT_AUTHORIZED = BadResponse('{"status":"NOT_AUTHORIZED","message":"not entitled"}')


def snap(d):
    return TickerSnapshot.from_dict(d)


def make_source(client, **kw):
    cache = PriceCache()
    return MassiveDataSource("k", cache, client=client, **kw), cache


def test_snapshot_helpers():
    assert snapshot_price(snap(FULL)) == 190.5
    assert abs(snapshot_timestamp(snap(FULL)) - 1765400000.1234567) < 1e-6   # ns -> s
    assert snapshot_price(snap(AFTER_RESET)) == 189.17
    assert snapshot_timestamp(snap(AFTER_RESET)) is None
    assert snapshot_price(snap({"ticker": "X"})) is None


async def test_start_fills_cache_in_snapshot_mode():
    client = MagicMock()
    client.get_snapshot_all.return_value = [snap(FULL)]
    src, cache = make_source(client)
    await src.start(["AAPL"])
    assert src.mode == "snapshot" and cache.get_price("AAPL") == 190.5
    await src.stop()


async def test_free_key_falls_back_to_eod():
    client = MagicMock()
    client.get_snapshot_all.side_effect = NOT_AUTHORIZED
    client.get_grouped_daily_aggs.return_value = [
        GroupedDailyAgg.from_dict({"T": "AAPL", "c": 190.4}),
        GroupedDailyAgg.from_dict({"T": "PYPL", "c": 61.2}),
    ]
    src, cache = make_source(client)
    await src.start(["AAPL"])
    assert src.mode == "eod" and cache.get_price("AAPL") == 190.4
    await src.add_ticker("PYPL")                       # from memory, no new request
    assert cache.get_price("PYPL") == 61.2
    assert client.get_grouped_daily_aggs.call_count == 1
    await src.stop()


async def test_add_ticker_prices_immediately_in_snapshot_mode():
    client = MagicMock()
    client.get_snapshot_all.side_effect = lambda *a, tickers, **k: [
        snap({**FULL, "ticker": t}) for t in tickers
    ]
    src, cache = make_source(client)
    await src.start(["AAPL"])
    await src.add_ticker("PYPL")
    assert cache.get_price("PYPL") == 190.5
    assert client.get_snapshot_all.call_args.kwargs["tickers"] == ["PYPL"]
    await src.stop()


async def test_errors_are_swallowed_and_empty_list_never_fetches():
    client = MagicMock()
    client.get_snapshot_all.side_effect = BadResponse('{"status":"ERROR"}')
    src, cache = make_source(client)
    await src.start(["AAPL"])                          # does not raise
    assert src.mode == "snapshot" and len(cache) == 0
    client.reset_mock()
    await src.remove_ticker("AAPL")
    await src._poll_once()
    client.get_snapshot_all.assert_not_called()        # [] would fetch the whole market
    await src.stop()


def test_latest_daily_closes_walks_back_over_weekend():
    client = MagicMock()
    client.get_grouped_daily_aggs.side_effect = [
        [], [], [GroupedDailyAgg.from_dict({"T": "AAPL", "c": 190.4})],
    ]
    assert latest_daily_closes(client, today=date(2026, 12, 13)) == {"AAPL": 190.4}
    days = [c.args[0] for c in client.get_grouped_daily_aggs.call_args_list]
    assert days == ["2026-12-13", "2026-12-12", "2026-12-11"]
```

### 14.5 SSE generator and route

```python
# tests/market/test_stream.py
import json

from fastapi import FastAPI

from app.market.cache import PriceCache
from app.market.stream import create_stream_router, price_events


def disconnect_after(n):
    calls = {"n": 0}
    async def is_disconnected():
        calls["n"] += 1
        return calls["n"] > n
    return is_disconnected


async def test_retry_then_full_snapshot_then_only_on_change():
    cache = PriceCache()
    cache.update("AAPL", 190.0)
    cache.update("MSFT", 420.0)
    frames = [f async for f in price_events(cache, disconnect_after(3), interval=0.001)]
    assert frames[0] == "retry: 1000\n\n"
    assert len(frames) == 2                      # unchanged cache -> no repeat events
    data = json.loads(frames[1].removeprefix("data: "))
    assert set(data) == {"AAPL", "MSFT"} and data["AAPL"]["session_open"] == 190.0


async def test_heartbeat_when_idle():
    frames = [f async for f in price_events(PriceCache(), disconnect_after(3),
                                            interval=0.001, heartbeat=0.0)]
    assert ": keep-alive\n\n" in frames


def test_router_factory_is_reusable():
    cache = PriceCache()
    app = FastAPI()
    app.include_router(create_stream_router(cache))
    create_stream_router(cache)                  # second call must not add a route to the first
    paths = [r.path for r in app.routes if getattr(r, "path", "") == "/api/stream/prices"]
    assert len(paths) == 1
```

### 14.6 Factory

```python
from app.market.cache import PriceCache
from app.market.factory import create_market_data_source
from app.market.massive_client import MassiveDataSource
from app.market.simulator import SimulatorDataSource


def test_factory(monkeypatch):
    monkeypatch.delenv("MASSIVE_API_KEY", raising=False)
    assert isinstance(create_market_data_source(PriceCache()), SimulatorDataSource)
    monkeypatch.setenv("MASSIVE_API_KEY", "   ")
    assert isinstance(create_market_data_source(PriceCache()), SimulatorDataSource)
    monkeypatch.setenv("MASSIVE_API_KEY", "abc")
    assert isinstance(create_market_data_source(PriceCache()), MassiveDataSource)
```

### 14.7 Manual check against the real API (optional, needs a key)

```bash
cd backend
MASSIVE_API_KEY=... uv run python -c "
import asyncio, logging
from app.market import PriceCache
from app.market.massive_client import MassiveDataSource
logging.basicConfig(level=logging.INFO)
async def main():
    c = PriceCache(); s = MassiveDataSource('$MASSIVE_API_KEY', c)
    await s.start(['AAPL', 'MSFT', 'NVDA']); print(s.mode, {t: u.price for t, u in c.get_all().items()})
    await s.stop()
asyncio.run(main())"
```

Expected: `snapshot {...}` on a paid key, `eod {...}` on a free key, three prices either way.

---

## 15. Changes vs Current Code

> **Status (2026-12-21):** items 1-10 and 12 are implemented in `backend/app/market/` and its
> tests (see `MARKET_DATA_REVIEW.md` §7). Item 11 (tracking helpers, lifespan wiring) belongs to
> the app layer and is still to be built.

Ordered by priority. Items 1-3 are bugs; the rest implement PLAN.md requirements or clean-ups.

| # | Change | File | Why |
|---|---|---|---|
| 1 | Read `last_trade.sip_timestamp` (ns) via `snapshot_timestamp()`; drop `last_trade.timestamp` (ms) | `massive_client.py` | `LastTrade` has no `timestamp`; every real snapshot raises `AttributeError` and is skipped, so Massive never writes a price. |
| 2 | Price fallback chain `snapshot_price()` | `massive_client.py` | `last_trade` is missing after the daily reset. |
| 3 | EOD mode on 403 `NOT_AUTHORIZED` (`latest_daily_closes`) | `massive_client.py` | Free keys cannot use snapshots at all; today a free key yields no prices. |
| 4 | Immediate fetch in `add_ticker` (snapshot mode); removal race guard; `client` injection; no `.upper()` | `massive_client.py` | Chat "add then trade" works; tests need no patching. |
| 5 | Add `session_open` (field) + `session_change_percent` (property), include both in `to_dict()` | `models.py` | PLAN.md §6. `session_open` is a new required positional field after `previous_price`: update direct `PriceUpdate(...)` constructions in `tests/market/test_models.py`. |
| 6 | Carry `session_open` forward in `update()`; `remove()` bumps `version`; `version` read under lock | `cache.py` | PLAN.md §6; removed tickers reach SSE clients promptly. |
| 7 | New `normalize_ticker()` / `TICKER_PATTERN`, exported | `tickers.py`, `__init__.py` | PLAN.md §6 ticker rule, shared by every route. |
| 8 | Optional `rng: np.random.Generator` used for all randomness; vectorized event draw; loop sleeps before first step; `add_ticker` no-op when already tracked | `simulator.py` | Deterministic tests; no flat reset on duplicate add. |
| 9 | Build `APIRouter` inside `create_stream_router`; `price_events(cache, is_disconnected, ...)`; 15s keep-alive comment | `stream.py` | Factory reusable; generator testable; idle connections survive proxies. |
| 10 | Replace `MagicMock` snapshots with `TickerSnapshot.from_dict(...)`; add tests from §14 | `tests/market/` | The mocks hid bug #1. |
| 11 | Tracking helpers and lifespan wiring | `app/services/tracking.py`, `app/main.py` | PLAN.md §6, §7 (outside the market package). |
| 12 | Update `backend/CLAUDE.md` "Core Types" to mention `session_open`, `session_change_percent`, `normalize_ticker` | docs | Keep agent docs accurate. |

Also add `python-dotenv` to `pyproject.toml` dependencies if the backend agent uses
`load_dotenv` (§13.1). No other new dependencies: `numpy`, `massive` and `fastapi` are already
there.

---

## 16. Edge Cases and Error Handling

| Situation | Behavior |
|---|---|
| Empty watchlist and no positions at startup | `start([])` succeeds; simulator steps nothing; Massive skips polls (never calls with `[]`). SSE sends `retry` then keep-alives. |
| Trade on a ticker with no cached price | `execute_trade` raises "no price available for TICKER" → 400 / chat `status: "error"`. |
| Unknown symbol added (simulator) | Invented price $50-$300, default params, 0.3 correlation. |
| Unknown symbol added (Massive) | Absent from snapshot/daily data → never priced; watchlist shows `price: null`; trades rejected. |
| Invalid symbol (`"AAPL1"`) | `normalize_ticker` raises before any source call → 400 "invalid ticker". |
| Massive 401 (bad key) | Logged every poll; app keeps running with no prices. Fix the key and restart. |
| Massive 429 | Client retries 3×; if still failing, logged and retried next cycle. Snapshot mode on paid plans should never hit it; EOD mode uses ≤5 requests/hour. |
| Massive network outage | Same: logged, cache keeps last prices (they just stop changing). |
| Market closed / delayed data | Repeated identical prices → `direction: "flat"`, no flash. |
| Remove a ticker that is still held | `untrack_if_unused` keeps it tracked; it leaves the watchlist but keeps streaming for the position. |
| Ticker removed while a Massive request is in flight | Result dropped by the `snap.ticker not in self._tickers` guard. |
| Remove then re-add a ticker | `session_open` restarts at the next price (change % resets to 0). |
| SSE client disconnects | `is_disconnected()` turns true within 0.5s; generator exits. Server shutdown cancels it cleanly. |
| Browser reconnects | `retry: 1000`; the first event after reconnect is the full current state. |
| Many SSE clients | Each costs one 0.5s poll of an integer plus one `json.dumps` per change; no shared queues. |
| Simulator internal error | Logged with traceback; loop continues next tick. |

---

## 17. Configuration Summary

| Setting | Where | Default | Notes |
|---|---|---|---|
| `MASSIVE_API_KEY` | env | empty | Non-blank → Massive; else simulator |
| `update_interval` | `SimulatorDataSource(...)` | 0.5 s | Simulator tick |
| `event_probability` | `SimulatorDataSource(...)` / `GBMSimulator(...)` | 0.001 | Per ticker per tick |
| `dt` | `GBMSimulator(...)` | 0.5 / 5,896,800 ≈ 8.48e-8 | Fraction of a trading year per tick |
| `rng` | `SimulatorDataSource(...)` / `GBMSimulator(...)` | `np.random.default_rng()` | Pass a seeded generator in tests |
| `poll_interval` | `MassiveDataSource(...)` | 15 s | Snapshot mode; 2-5 s is fine on paid plans |
| `eod_interval` | `MassiveDataSource(...)` | 3600 s | EOD mode (free key) |
| `interval` | `create_stream_router(...)` | 0.5 s | SSE version check / push cadence |
| `heartbeat` | `create_stream_router(...)` | 15 s | Keep-alive comment when idle |
| SSE `retry` | `price_events` | 1000 ms | EventSource reconnect delay |
| Unknown-ticker price range | `GBMSimulator._add_ticker_internal` | $50-$300 | Simulator only |
