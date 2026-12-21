# Market Data Interface

The unified Python API the FinAlly backend uses for stock prices. One interface, two
implementations: the Massive REST poller when `MASSIVE_API_KEY` is set, the GBM simulator otherwise.
Everything downstream (SSE, portfolio valuation, trades, chat context) reads one shared
`PriceCache` and never knows which source is running.

Most of this already exists in `backend/app/market/`. §11 lists the changes needed to match
PLAN.md and to make the Massive source work against the real API. API facts are in
`MASSIVE_API.md`; simulator internals are in `MARKET_SIMULATOR.md`.

## 1. Architecture

```
                    create_market_data_source(cache)
                     (reads MASSIVE_API_KEY)
                               |
              +----------------+----------------+
              |                                 |
     SimulatorDataSource                MassiveDataSource
     GBM step every 0.5s                REST poll every 15s (snapshot)
                                        or hourly (end-of-day, free key)
              |                                 |
              +------------> PriceCache <-------+
                         (latest price, previous price,
                          session open, timestamp; version counter)
                               |
        +----------------------+----------------------+
        |                      |                      |
  GET /api/stream/prices   portfolio valuation    trade execution
  (SSE, every 0.5s)        GET /api/portfolio     POST /api/portfolio/trade, chat
```

Rules:
- **Producers write, consumers read.** Only the active source writes to the cache. No consumer
  calls the source for a price.
- **The source decides what to track; the app decides which tickers.** The app tells the source to
  add/remove tickers (the union of watchlist and positions, §7); the source keeps prices flowing.
- **Prices in the cache are rounded to 2 decimals.**

## 2. Module Layout (`backend/app/market/`)

| Module | Contents |
|---|---|
| `models.py` | `PriceUpdate` dataclass |
| `cache.py` | `PriceCache` |
| `interface.py` | `MarketDataSource` ABC |
| `tickers.py` | `normalize_ticker()` (new) |
| `simulator.py` | `GBMSimulator`, `SimulatorDataSource` |
| `seed_prices.py` | Seed prices, GBM params, correlation groups |
| `massive_client.py` | `MassiveDataSource` |
| `factory.py` | `create_market_data_source()` |
| `stream.py` | `create_stream_router()` (SSE) |
| `__init__.py` | Public exports |

Public imports:

```python
from app.market import (
    PriceCache, PriceUpdate, MarketDataSource,
    create_market_data_source, create_stream_router, normalize_ticker,
)
```

## 3. `PriceUpdate`

Immutable snapshot of one ticker. Adds `session_open` to the existing model (PLAN.md §6).

```python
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
        """Absolute change from the previous tick."""
        return round(self.price - self.previous_price, 4)

    @property
    def change_percent(self) -> float:
        """Percent change from the previous tick."""
        return _pct(self.price, self.previous_price)

    @property
    def direction(self) -> str:
        """'up', 'down' or 'flat' relative to the previous tick."""
        if self.price > self.previous_price:
            return "up"
        if self.price < self.previous_price:
            return "down"
        return "flat"

    @property
    def session_change_percent(self) -> float:
        """Percent change since the first price seen this backend session."""
        return _pct(self.price, self.session_open)

    def to_dict(self) -> dict:
        """Serialize for JSON / SSE."""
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


def _pct(new: float, base: float) -> float:
    return round((new - base) / base * 100, 4) if base else 0.0
```

Semantics:
- `previous_price`, `change`, `change_percent`, `direction`: relative to the previous **cache
  update** for this ticker. They drive the green/red flash.
- `session_open`: the first price the cache saw for the ticker since the backend started
  (simulator: the seed price; Massive: the first polled price). Drives "change %" in the watchlist.
  There is no real daily open/close.
- On the first update, `previous_price == session_open == price` and `direction == "flat"`.

## 4. `PriceCache`

Thread-safe (a `threading.Lock`, because the Massive client runs in a worker thread via
`asyncio.to_thread`). Same API as today; `update()` now carries `session_open` forward.

```python
class PriceCache:
    """Latest price per ticker. Written by one data source, read by everyone else."""

    def update(self, ticker: str, price: float, timestamp: float | None = None) -> PriceUpdate:
        """Store a new price, deriving previous_price and session_open from the prior entry."""
        with self._lock:
            prev = self._prices.get(ticker)
            price = round(price, 2)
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

    def get(self, ticker: str) -> PriceUpdate | None: ...
    def get_price(self, ticker: str) -> float | None: ...
    def get_all(self) -> dict[str, PriceUpdate]: ...      # shallow copy
    def remove(self, ticker: str) -> None: ...
    @property
    def version(self) -> int: ...                          # bumps on every update
```

Removing a ticker drops its `session_open`; if it is added back later, its session restarts at the
next price. That is acceptable and simple.

## 5. `MarketDataSource` (unchanged)

```python
class MarketDataSource(ABC):
    """Produces prices for a set of tickers into a PriceCache on its own schedule."""

    @abstractmethod
    async def start(self, tickers: list[str]) -> None:
        """Start the background task. Call once. Should leave the cache populated on return."""

    @abstractmethod
    async def stop(self) -> None:
        """Cancel the background task. Safe to call more than once."""

    @abstractmethod
    async def add_ticker(self, ticker: str) -> None:
        """Track a ticker (no-op if tracked). Simulator prices it immediately; Massive on the next poll."""

    @abstractmethod
    async def remove_ticker(self, ticker: str) -> None:
        """Stop tracking a ticker and remove it from the cache (no-op if not tracked)."""

    @abstractmethod
    def get_tickers(self) -> list[str]:
        """Currently tracked tickers."""
```

Contract details both implementations must honor:
- Tickers passed in are already normalized (§6). Sources do not validate.
- `start()` writes an initial price for every ticker it can before returning, so the first SSE
  event and the first trade have data.
- A failing poll/step is logged and retried on the next cycle; the background task never dies.
- `remove_ticker()` always calls `cache.remove(ticker)`.

## 6. Ticker Normalization (new, `tickers.py`)

One function used by every entry point (watchlist API, trade API, chat actions):

```python
TICKER_PATTERN = re.compile(r"^[A-Z.]{1,10}$")


def normalize_ticker(raw: str) -> str:
    """Uppercase and strip a ticker; raise ValueError if it is not 1-10 letters or dots."""
    ticker = raw.strip().upper()
    if not TICKER_PATTERN.match(ticker):
        raise ValueError(f"invalid ticker: {raw!r}")
    return ticker
```

API routes turn the `ValueError` into a 400. With the simulator any valid symbol gets an invented
price; with Massive an unknown symbol never receives a price (it is absent from the snapshot), so
trading it fails with "no price available for TICKER".

## 7. Tracked Tickers = Watchlist ∪ Positions

The source tracks every ticker that is on the watchlist **or** held, so positions are always priced.
This logic lives in the app layer (it needs the database), not in the market package. Two small
functions in e.g. `app/services/tracking.py`:

```python
async def track(source: MarketDataSource, ticker: str) -> None:
    """Make sure the source is producing prices for ticker."""
    await source.add_ticker(ticker)


async def untrack_if_unused(source: MarketDataSource, ticker: str) -> None:
    """Stop tracking ticker unless it is still watched or held."""
    if not db.is_on_watchlist(ticker) and not db.has_position(ticker):
        await source.remove_ticker(ticker)
```

When to call them:

| Event | Call |
|---|---|
| Startup | `source.start(sorted(db.watchlist_tickers() | db.position_tickers()))` |
| Watchlist add | `track(source, t)` |
| Watchlist remove | `untrack_if_unused(source, t)` (after the DB delete) |
| Buy | `track(source, t)` (no-op if already tracked) |
| Sell to zero | `untrack_if_unused(source, t)` (after the position row is deleted) |

A buy can only happen for a ticker that already has a cached price, so it is always already
tracked; the `track` call is kept for clarity and costs nothing.

## 8. Implementations

### 8.1 `SimulatorDataSource` (default)

- `start(tickers)`: builds a `GBMSimulator`, writes each seed price to the cache, starts a task that
  calls `step()` every 0.5s and writes every price.
- `add_ticker(t)`: adds to the simulator (seed price or a random plausible price for unknown
  symbols) and writes it to the cache immediately, so the ticker is tradable at once.
- `remove_ticker(t)`: removes from the simulator and the cache.

Full design: `MARKET_SIMULATOR.md`.

### 8.2 `MassiveDataSource` (when `MASSIVE_API_KEY` is set)

Polls the Massive REST API with the synchronous `massive.RESTClient`, run via `asyncio.to_thread`.
It has **two modes**, chosen automatically on `start()`, because free keys cannot use the snapshot
endpoint (see `MASSIVE_API.md` §2):

| Mode | When | Endpoint | Interval | Prices |
|---|---|---|---|---|
| `snapshot` | Starter plan or higher | `get_snapshot_all("stocks", tickers=[...])` | 15s (constructor arg) | Last trade, 15-min delayed (real-time on Advanced) |
| `eod` | Free Basic plan (snapshot returns 403 `NOT_AUTHORIZED`) | `get_grouped_daily_aggs(date)` | 1 hour | Latest daily close |

```python
class MassiveDataSource(MarketDataSource):
    """MarketDataSource backed by the Massive REST API."""

    def __init__(self, api_key: str, price_cache: PriceCache,
                 poll_interval: float = 15.0, eod_interval: float = 3600.0) -> None:
        self._client = RESTClient(api_key=api_key)
        self._cache = price_cache
        self._poll_interval = poll_interval
        self._eod_interval = eod_interval
        self._tickers: list[str] = []
        self._mode = "snapshot"
        self._eod_closes: dict[str, float] = {}
        self._task: asyncio.Task | None = None

    async def start(self, tickers: list[str]) -> None:
        self._tickers = list(tickers)
        await self._poll_once()            # detects the mode and fills the cache
        self._task = asyncio.create_task(self._poll_loop(), name="massive-poller")

    async def add_ticker(self, ticker: str) -> None:
        if ticker not in self._tickers:
            self._tickers.append(ticker)
            if ticker in self._eod_closes:  # eod mode: price is already in memory
                self._cache.update(ticker, self._eod_closes[ticker])

    async def _poll_loop(self) -> None:
        while True:
            await asyncio.sleep(self._eod_interval if self._mode == "eod" else self._poll_interval)
            await self._poll_once()

    async def _poll_once(self) -> None:
        """One poll; log and swallow errors so the loop keeps going."""
        try:
            if self._mode == "snapshot":
                await self._poll_snapshot()
            else:
                await self._poll_eod()
        except Exception:
            logger.exception("Massive poll failed")

    async def _poll_snapshot(self) -> None:
        try:
            snaps = await asyncio.to_thread(
                self._client.get_snapshot_all, "stocks", tickers=self._tickers)
        except BadResponse as e:
            if "NOT_AUTHORIZED" not in str(e):
                raise
            logger.warning("Massive key has no snapshot access; using end-of-day prices")
            self._mode = "eod"
            await self._poll_eod()
            return
        for snap in snaps:
            price = snapshot_price(snap)
            if price:
                self._cache.update(snap.ticker, price, snapshot_timestamp(snap))

    async def _poll_eod(self) -> None:
        self._eod_closes = await asyncio.to_thread(latest_daily_closes, self._client)
        for ticker in self._tickers:
            if ticker in self._eod_closes:
                self._cache.update(ticker, self._eod_closes[ticker])
```

`snapshot_price`, `snapshot_timestamp` and `latest_daily_closes` are the helpers from
`MASSIVE_API.md` §5-6:
- price fallback order `last_trade.price` -> `min.close` -> `day.close` -> `prev_day.close`
  (snapshot fields are empty for a while after the 9:00 PM ET daily reset);
- timestamp is `last_trade.sip_timestamp` (**nanoseconds**) / 1e9, else `updated` / 1e9;
- grouped daily walks back from today until a date has results (max 5 requests).

Behavior notes:
- With a 15-minute-delayed plan or outside market hours the price often does not change between
  polls. The cache still records an update (`direction == "flat"`), which is correct: no flash.
- Rate limits: snapshot mode makes 1 request per poll (paid plans are unlimited). EOD mode makes
  1-5 requests per hour, well inside the free 5/minute.
- The client retries 429/5xx internally (3 retries).

### 8.3 Factory

```python
def create_market_data_source(price_cache: PriceCache) -> MarketDataSource:
    """MassiveDataSource if MASSIVE_API_KEY is set and non-empty, else SimulatorDataSource."""
    api_key = os.environ.get("MASSIVE_API_KEY", "").strip()
    if api_key:
        return MassiveDataSource(api_key=api_key, price_cache=price_cache)
    return SimulatorDataSource(price_cache=price_cache)
```

## 9. SSE Endpoint

`create_stream_router(cache)` returns an `APIRouter` with `GET /api/stream/prices`:
- first yields `retry: 1000\n\n`;
- every 0.5s, if `cache.version` changed, yields one `data: {...}\n\n` event with **all** cached
  tickers keyed by symbol, each `PriceUpdate.to_dict()` (shape in PLAN.md §6);
- stops when `request.is_disconnected()`.

## 10. Wiring in the FastAPI Lifespan

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()                                             # create tables, seed
    cache = PriceCache()
    source = create_market_data_source(cache)
    await source.start(sorted(db.watchlist_tickers() | db.position_tickers()))
    app.state.price_cache = cache
    app.state.market_source = source
    snapshot_task = asyncio.create_task(record_snapshots_every(30, cache))
    yield
    snapshot_task.cancel()
    await source.stop()


app = FastAPI(lifespan=lifespan)
```

Routes reach the cache and source through `request.app.state`. The SSE router needs the cache when
it is built, so include it inside the lifespan before `yield`, or have the stream handler read
`request.app.state.price_cache` (simpler; then the router needs no factory argument).

Typical reads:

```python
price = cache.get_price("AAPL")                 # trade fill price, None -> 400 "no price available"
update = cache.get("AAPL")                      # watchlist row: price + session_change_percent
prices = {t: u.price for t, u in cache.get_all().items()}   # portfolio valuation / chat context
```

## 11. Changes Needed vs Current Code

> **Status (2026-12-21):** items 1-6 are implemented; item 7 (tracked-ticker helpers) is app-layer
> work still to be built.

| # | Change | Where | Why |
|---|---|---|---|
| 1 | **Read `last_trade.sip_timestamp` (ns) instead of `last_trade.timestamp` (ms)** | `massive_client.py` | `LastTrade` has no `timestamp` attribute. Today every real snapshot raises `AttributeError` and is skipped, so no prices ever reach the cache. Unit tests miss it because they use `MagicMock` snapshots, which accept any attribute. Build test snapshots with `TickerSnapshot.from_dict({...})` instead. |
| 2 | Price fallback chain (`snapshot_price`) | `massive_client.py` | `last_trade` can be missing after the daily reset |
| 3 | EOD mode on 403 `NOT_AUTHORIZED` | `massive_client.py` | Free keys cannot call the snapshot endpoint |
| 4 | Add `session_open` + `session_change_percent` | `models.py`, `cache.py` | PLAN.md §6 |
| 5 | Add `normalize_ticker()` | new `tickers.py` | PLAN.md §6 ticker rules, shared by all routes |
| 6 | Build the router inside `create_stream_router` (not a module-level `router`) | `stream.py` | Calling the factory twice (e.g. in tests) registers the route twice on the shared router |
| 7 | Tracked-ticker union helpers | app layer | PLAN.md §6 |

## 12. Testing

- `PriceCache`: first update sets `session_open == price`; later updates keep it; `remove` then
  re-add restarts it; `version` increments.
- `PriceUpdate.to_dict()` contains all nine SSE fields.
- Massive: feed `TickerSnapshot.from_dict(...)` objects built from the JSON in `MASSIVE_API.md`,
  including one with no `lastTrade` and one with only `prevDay`; a `BadResponse('{"status":"NOT_AUTHORIZED"}')`
  from the snapshot switches to EOD mode; EOD `add_ticker` writes the close immediately.
- Both sources: `start()` leaves the cache populated; `remove_ticker` clears the cache entry.
- Factory: env var empty/whitespace -> simulator; set -> Massive.
