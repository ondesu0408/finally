# Backend — Developer Guide

## Project Setup

```bash
cd backend
uv sync --extra dev   # Install all dependencies including test/lint tools (Python 3.12, see .python-version)
```

## App Structure

- `app/main.py` — `create_app()` builds the cache, source and routers; the lifespan runs `db.init_db()`, the market source and the 30s snapshot task. Run with `uv run uvicorn app.main:app --timeout-graceful-shutdown 3` (without the timeout, open SSE connections block shutdown).
- `app/routes/` — thin `create_*_router(cache, source)` factories; `ValueError` from a service becomes a 400.
- `app/services/` — trading and watchlist rules, shared by routes and `app/chat/`. They run on the event loop, not in threads: that keeps price and balances consistent within a trade.
- `db/` — synchronous SQLite functions (`import db`).
- All errors are `{"detail": "<string>"}`; request validation errors are 400.
- `tests/conftest.py` gives every test a temp `DB_PATH`, and provides `client`, `source` and `cache` with fixed prices of 100.00.

## Market Data API

The market data subsystem lives in `app/market/`. Use these imports:

```python
from app.market import (
    PriceCache, PriceUpdate, MarketDataSource,
    create_market_data_source, create_stream_router, normalize_ticker,
)
```

### Core Types

- **`PriceUpdate`** — Immutable dataclass: `ticker`, `price`, `previous_price`, `session_open` (required), `timestamp`, plus properties `change`, `change_percent`, `session_change_percent`, `direction` ("up"/"down"/"flat"), and `to_dict()` for JSON serialization.

- **`PriceCache`** — Thread-safe in-memory store. Key methods:
  - `update(ticker, price, timestamp=None) -> PriceUpdate`
  - `get(ticker) -> PriceUpdate | None`
  - `get_price(ticker) -> float | None`
  - `get_all() -> dict[str, PriceUpdate]`
  - `remove(ticker)`
  - `version` property — monotonic counter, increments on every update and every removal (for SSE change detection)
  - Prices are rounded to 2 decimals in `update()`; `session_open` is the first price seen and is carried forward

- **`MarketDataSource`** — Abstract interface implemented by `SimulatorDataSource` and `MassiveDataSource`. Lifecycle: `start(tickers)` (once) -> `add_ticker()` / `remove_ticker()` -> `stop()`. Sources expect already-normalized tickers; `add_ticker` prices the ticker before returning whenever the source can.

- **`normalize_ticker(raw) -> str`** — Strips and uppercases; raises `ValueError("invalid ticker: ...")` unless it matches `TICKER_PATTERN` (`^[A-Z.]{1,10}$`). Call it in every route/chat action that takes a ticker and turn the error into a 400.

- **`create_market_data_source(cache)`** — Factory. Returns `MassiveDataSource` if `MASSIVE_API_KEY` is set, otherwise `SimulatorDataSource`. Massive uses snapshots on paid keys and falls back to end-of-day closes on free keys automatically.

### SSE Streaming

```python
from app.market import create_stream_router

router = create_stream_router(price_cache)  # Returns a new FastAPI APIRouter on each call
# Endpoint: GET /api/stream/prices (text/event-stream)
# Frames: "retry: 1000", then the full state as `data: {...}` whenever the cache changed,
# `: keep-alive` after 15s idle. The generator is `price_events(cache, is_disconnected)`.
```

### Seed Data

Default tickers: AAPL, GOOGL, MSFT, AMZN, TSLA, NVDA, META, JPM, V, NFLX. Seed prices and per-ticker volatility/drift params are in `app/market/seed_prices.py`.

## Running Tests

```bash
uv run --extra dev pytest -v              # All tests
uv run --extra dev pytest --cov=app       # With coverage
uv run --extra dev ruff check app/ tests/ # Lint
```

## Demo

```bash
uv run --extra dev market_data_demo.py   # Live terminal dashboard (rich is a dev dependency)
```
