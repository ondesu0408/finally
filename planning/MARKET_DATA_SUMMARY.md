# Market Data Backend — Summary

**Status:** Complete and ready for integration. All findings in `MARKET_DATA_REVIEW.md` are
resolved (see its §7). 145 tests pass with 99% coverage; ruff is clean.

## What Was Built

A complete market data subsystem in `backend/app/market/` (10 modules) providing live price
simulation and real market data via a unified interface. The code follows
`MARKET_DATA_DESIGN.md`.

### Architecture

```
MarketDataSource (ABC)
├── SimulatorDataSource  →  GBM simulator (default, no API key needed)
└── MassiveDataSource    →  Massive (Polygon.io) REST poller (when MASSIVE_API_KEY set)
                            snapshot mode (paid keys, 15s) / end-of-day mode (free keys, 1h)
        │
        ▼
   PriceCache (thread-safe, in-memory; latest, previous, session open)
        │
        ├──→ SSE stream endpoint (/api/stream/prices)
        ├──→ Portfolio valuation
        └──→ Trade execution
```

### Modules

| File | Purpose |
|------|---------|
| `models.py` | `PriceUpdate`: immutable frozen dataclass (ticker, price, previous_price, session_open, timestamp + derived change, change_percent, direction, session_change_percent) |
| `interface.py` | `MarketDataSource`: abstract base class defining `start/stop/add_ticker/remove_ticker/get_tickers` and the contract both sources honor |
| `cache.py` | `PriceCache`: thread-safe price store; rounds to cents, carries `session_open` forward, version counter bumped on update and remove |
| `tickers.py` | `normalize_ticker()` / `TICKER_PATTERN` (`^[A-Z.]{1,10}$`), used by every API entry point |
| `seed_prices.py` | Realistic seed prices, per-ticker GBM params (drift/volatility), correlation groups |
| `simulator.py` | `GBMSimulator` (GBM with Cholesky-correlated moves, injectable `numpy` RNG) + `SimulatorDataSource` |
| `massive_client.py` | `MassiveDataSource` + pure helpers `snapshot_price`, `snapshot_timestamp`, `latest_daily_closes` |
| `factory.py` | `create_market_data_source()`: selects simulator or Massive based on `MASSIVE_API_KEY` |
| `stream.py` | `create_stream_router()` (fresh router per call) + testable `price_events()` generator with 15s keep-alive |

### Key Design Decisions

- **Strategy pattern**: both data sources implement the same ABC; downstream code is source-agnostic
- **PriceCache as single point of truth**: producers write, consumers read; no direct coupling
- **Tickers are normalized at the API boundary** (`normalize_ticker`); sources assume clean input
- **`add_ticker` prices immediately** in every source/mode, so chat "add then trade" works
- **GBM with correlated moves**: Cholesky decomposition of a sector-based correlation matrix; tech
  0.6, finance 0.5, TSLA and cross-sector 0.3 (verified statistically in the tests)
- **Random shock events**: ~0.1% chance per tick per ticker of a 2-5% move for visual drama
- **Massive free keys work**: a 403 `NOT_AUTHORIZED` on the snapshot switches to end-of-day closes
- **SSE over WebSockets**: simpler, one-way push, universal browser support

## Test Suite

**145 tests, all passing**, in 8 modules under `backend/tests/market/` (Python 3.12, pinned via
`backend/.python-version`).

| Module | Covers |
|--------|--------|
| `test_models.py` | `PriceUpdate` math and the exact SSE `to_dict()` shape |
| `test_cache.py` | rounding, session open, version on update/remove, concurrent writers |
| `test_tickers.py` | valid/invalid symbols |
| `test_simulator.py` | GBM unit tests + seeded statistics (volatility, sector correlations, events) |
| `test_simulator_source.py` | async lifecycle, immediate pricing, duplicate add, error resilience |
| `test_massive.py` | real `TickerSnapshot`/`GroupedDailyAgg` models, fallback chain, EOD mode, removal race |
| `test_stream.py` | SSE frames, change detection, empty state, heartbeat, router factory, real ASGI route |
| `test_factory.py` | env-var source selection |

Coverage: 99% (one defensive guard in `simulator.py` uncovered).

## Demo

A Rich terminal demo is available at `backend/market_data_demo.py`:

```bash
cd backend
uv run --extra dev market_data_demo.py
```

It shows a live-updating dashboard with all 10 tickers, sparklines, color-coded direction arrows,
and an event log for notable price moves. It runs for 60 seconds or until Ctrl+C.

## Usage for Downstream Code

```python
from app.market import PriceCache, create_market_data_source, create_stream_router, normalize_ticker

# Startup (FastAPI lifespan)
cache = PriceCache()
source = create_market_data_source(cache)  # Reads MASSIVE_API_KEY
await source.start(sorted(watchlist_tickers | position_tickers))
app.include_router(create_stream_router(cache))

# Every route that accepts a ticker
ticker = normalize_ticker(raw)  # ValueError -> 400 {"detail": "invalid ticker: ..."}

# Read prices
update = cache.get("AAPL")          # PriceUpdate or None
price = cache.get_price("AAPL")     # float or None -> 400 "no price available for AAPL"
all_prices = cache.get_all()        # dict[str, PriceUpdate]

# Tracked tickers = watchlist ∪ positions (see MARKET_DATA_DESIGN.md §13.3)
await source.add_ticker("TSLA")     # priced on return
await source.remove_ticker("GOOGL") # only if neither watched nor held

# Shutdown
await source.stop()
```

Still to build outside the market package (owned by the backend agent): the tracked-ticker
helpers and lifespan wiring described in `MARKET_DATA_DESIGN.md` §13.
