# Market Simulator

Approach and code structure for the built-in price simulator: the default market data source when
`MASSIVE_API_KEY` is not set. It implements `MarketDataSource` (see `MARKET_INTERFACE.md`) and runs
in-process with no network access.

Code: `backend/app/market/simulator.py` and `backend/app/market/seed_prices.py` (already built;
§9 lists the small changes still planned).

## 1. Goals

- **Looks real**: prices wander continuously, never go negative, volatile names move more.
- **Feels alive**: an update every 500ms, sector moves (tech moves together), occasional jumps.
- **Works for any symbol**: a user can add `PYPL` or `ZZZ` and get a plausible price at once.
- **Cheap and simple**: one numpy draw per tick; no history, no order book.

## 2. Model: Geometric Brownian Motion

Each tick, every price is multiplied by a lognormal factor:

```
S(t+dt) = S(t) * exp((mu - sigma^2 / 2) * dt + sigma * sqrt(dt) * Z)
```

| Symbol | Meaning |
|---|---|
| `mu` | Annualized drift (expected return), e.g. 0.05 |
| `sigma` | Annualized volatility, e.g. 0.22 |
| `dt` | Tick length as a fraction of a trading year |
| `Z` | Standard normal draw, correlated across tickers (§3) |

Why GBM: it is the standard model behind Black-Scholes, keeps prices positive, makes moves
proportional to price (a $800 stock moves more dollars than a $50 one), and is one line of math.

Time step: 500ms over a trading year of 252 days x 6.5 hours:

```
dt = 0.5 / (252 * 6.5 * 3600) = 0.5 / 5,896,800 ≈ 8.48e-8
```

Resulting move sizes (measured):

| Ticker | sigma | Per-tick std dev | In dollars | Over 1 hour |
|---|---|---|---|---|
| JPM | 0.18 | 0.0052% | ~$0.01 | ~0.44% |
| AAPL | 0.22 | 0.0064% | ~$0.012 | ~0.54% |
| NVDA | 0.40 | 0.0117% | ~$0.09 | ~0.99% |
| TSLA | 0.50 | 0.0146% | ~$0.036 | ~1.24% |

So ticks move about a cent and a session drifts by a realistic fraction of a percent per hour.
Because the cache rounds to 2 decimals, about **20% of ticks are flat** for low-priced, low-vol
names — those produce no flash, which looks natural. The drift term `mu * dt` is negligible per
tick; it only matters over very long runs.

## 3. Correlated Moves

Real stocks move together. Correlated normals come from a Cholesky factor of a correlation matrix:

```
C = correlation matrix (n x n, ones on the diagonal)
L = cholesky(C)                      # lower triangular, C = L @ L.T
z = L @ standard_normal(n)           # z has correlation C
```

Pairwise correlation by sector (`seed_prices.py`):

| Pair | rho |
|---|---|
| Both tech (AAPL, GOOGL, MSFT, AMZN, META, NVDA, NFLX) | 0.6 |
| Both finance (JPM, V) | 0.5 |
| Anything with TSLA | 0.3 (it does its own thing) |
| Cross-sector, or any unknown ticker | 0.3 |

This block structure is always positive definite (it is a common market factor plus sector
factors), so `np.linalg.cholesky` never fails; verified with 70 tickers. The matrix is rebuilt
whenever a ticker is added or removed — O(n^3) but n is tens, so it is instant.

## 4. Random Events

For drama, each ticker has a 0.1% chance per tick of a sudden 2-5% jump, up or down:

```python
if random.random() < event_probability:          # 0.001
    shock = random.uniform(0.02, 0.05) * random.choice([-1, 1])
    price *= 1 + shock
```

With 10 tickers at 2 ticks/second that is about one event every 50 seconds somewhere on the
watchlist: often enough to be noticed, rare enough to stay believable.

## 5. Seed Prices and Parameters

`seed_prices.py` holds all tunable data, so the simulator code has no magic numbers:

```python
SEED_PRICES = {"AAPL": 190.00, "GOOGL": 175.00, "MSFT": 420.00, "AMZN": 185.00, "TSLA": 250.00,
               "NVDA": 800.00, "META": 500.00, "JPM": 195.00, "V": 280.00, "NFLX": 600.00}

TICKER_PARAMS = {"AAPL": {"sigma": 0.22, "mu": 0.05}, "TSLA": {"sigma": 0.50, "mu": 0.03},
                 "NVDA": {"sigma": 0.40, "mu": 0.08}, "JPM": {"sigma": 0.18, "mu": 0.04}, ...}

DEFAULT_PARAMS = {"sigma": 0.25, "mu": 0.05}     # any ticker not listed

CORRELATION_GROUPS = {"tech": {...}, "finance": {"JPM", "V"}}
INTRA_TECH_CORR, INTRA_FINANCE_CORR, CROSS_GROUP_CORR, TSLA_CORR = 0.6, 0.5, 0.3, 0.3
```

Unknown symbols start at a random price in $50-$300 with `DEFAULT_PARAMS` and cross-sector
correlation. The seed (or invented) price is the ticker's first cache entry, so it becomes its
`session_open` and "change %" starts at 0.

## 6. Code Structure

Two classes with separate jobs: pure math, and async plumbing.

```
GBMSimulator                      pure, synchronous, no I/O - easy to unit test
  __init__(tickers, dt, event_probability)
  step() -> dict[str, float]      advance all tickers one tick, return rounded prices
  add_ticker(t) / remove_ticker(t)   update state, rebuild Cholesky
  get_price(t) / get_tickers()
  _rebuild_cholesky()
  _pairwise_correlation(t1, t2)   sector rules from §3

SimulatorDataSource(MarketDataSource)    owns the asyncio task and the PriceCache writes
  start(tickers)      build GBMSimulator, write seed prices to cache, start loop task
  stop()              cancel task
  add_ticker(t)       sim.add_ticker + write its price to the cache immediately
  remove_ticker(t)    sim.remove_ticker + cache.remove
  get_tickers()
  _run_loop()         every 0.5s: step(), write each price; log and continue on error
```

The hot path:

```python
def step(self) -> dict[str, float]:
    """Advance all tickers by one time step. Returns {ticker: new_price}."""
    n = len(self._tickers)
    if n == 0:
        return {}
    z = np.random.standard_normal(n)
    if self._cholesky is not None:          # None when n == 1
        z = self._cholesky @ z
    result = {}
    for i, ticker in enumerate(self._tickers):
        mu, sigma = self._params[ticker]["mu"], self._params[ticker]["sigma"]
        self._prices[ticker] *= math.exp((mu - 0.5 * sigma**2) * self._dt
                                         + sigma * math.sqrt(self._dt) * z[i])
        if random.random() < self._event_prob:
            self._prices[ticker] *= 1 + random.uniform(0.02, 0.05) * random.choice([-1, 1])
        result[ticker] = round(self._prices[ticker], 2)
    return result
```

The async loop:

```python
async def _run_loop(self) -> None:
    """Step the simulation, write to the cache, sleep."""
    while True:
        try:
            for ticker, price in self._sim.step().items():
                self._cache.update(ticker=ticker, price=price)
        except Exception:
            logger.exception("Simulator step failed")
        await asyncio.sleep(self._interval)
```

Design points:
- The simulator keeps **full-precision** internal prices and only rounds what it returns, so
  rounding never compounds.
- It is the only writer to the cache. Its writes happen on the event loop; the cache lock exists
  for the Massive source, which writes from a worker thread.
- `add_ticker` writes to the cache right away, so a newly watched ticker shows a price and can be
  traded before the next tick.
- Everything runs in one asyncio task; no threads.

## 7. Data Flow per Tick

```
asyncio.sleep(0.5) -> GBMSimulator.step()
  -> 1 numpy draw (n normals) -> L @ z -> n GBM updates (+ rare jump) -> round
  -> PriceCache.update() per ticker (previous_price, session_open carried, version += 1)
  -> SSE generator sees a new version within 0.5s -> one event with all tickers
```

## 8. Testing

`GBMSimulator` has no I/O, so most tests are plain synchronous unit tests:
- Prices stay positive over 10,000 steps; `step()` returns every tracked ticker.
- Statistical check: the std dev of log returns over many steps is close to `sigma * sqrt(dt)`
  (with `event_probability=0` so jumps do not distort it).
- Correlation check: sample correlation of tech-pair log returns is near 0.6, TSLA pairs near 0.3.
- With `event_probability=1.0`, every tick moves at least 2%.
- Add/remove rebuilds the Cholesky factor; one ticker -> no factor; unknown symbol gets a price in
  $50-$300 and default params.
- `SimulatorDataSource` (async, `pytest-asyncio`): `start()` fills the cache; prices change after a
  few intervals (use `update_interval=0.01`); `add_ticker` is priced immediately; `remove_ticker`
  clears the cache; `stop()` is idempotent.

## 9. Planned Changes

> **Status (2026-12-21):** implemented. `GBMSimulator` and `SimulatorDataSource` accept `rng`.

| Change | Why |
|---|---|
| Accept an optional `rng: np.random.Generator` and use it for both the normals and the jumps (instead of global `np.random` + `random`) | Deterministic tests with one seed (`np.random.default_rng(42)`) |

`session_open` needs no simulator change: `PriceCache` records the first price it sees, which is
the seed price. Everything else in the current implementation already matches this design.
