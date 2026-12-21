# Market Data Backend — Code Review

**Date:** 2026-12-21
**Scope:** `backend/app/market/` (9 modules), `backend/tests/` (6 test modules + conftest),
`backend/pyproject.toml`, `backend/market_data_demo.py`, measured against `PLAN.md`,
`MARKET_DATA_DESIGN.md` (the target design), `MARKET_INTERFACE.md`, `MARKET_SIMULATOR.md`,
`MASSIVE_API.md` and `MARKET_DATA_SUMMARY.md`.
**Previous review:** `archive/MARKET_DATA_REVIEW.md` (2026-02-10). Its 7 issues were fixed, except
the module-level router (§3.6 there), which is still open (M3 below).

---

## 1. Verdict

The **simulator path is solid and ready for the rest of the backend to build on.** The GBM math is
correct (verified statistically), the cache is sound, and the SSE endpoint produces exactly the
wire format in PLAN.md §6 (verified against a live server).

The **Massive path does not work against the real API.** Every real snapshot is rejected, so with
`MASSIVE_API_KEY` set the app starts but never shows a price. The unit tests pass only because they
use `MagicMock` snapshots, which accept any attribute. This was predicted in `MARKET_DATA_DESIGN.md`
§15 #1 and is still open, along with most of the other §15 items.

`MARKET_DATA_SUMMARY.md` says "Complete, tested, reviewed, all issues resolved". That is out of
date and should be corrected (see D1).

| Area | Status |
|---|---|
| GBM simulator + `SimulatorDataSource` | Good. Minor issues only |
| `PriceCache` / `PriceUpdate` (incl. new `session_open`) | Good. Minor issues |
| SSE `/api/stream/prices` | Works. Factory bug and missing tests |
| Factory | Good |
| `MassiveDataSource` | **Broken against the real API** |
| Ticker normalization (`normalize_ticker`) | **Not implemented** (PLAN.md §6) |
| Tests | 79/79 pass, but key gaps hide the Massive bug |

---

## 2. Test, Coverage and Lint Results

Command: `cd backend && uv sync --extra dev && uv run --extra dev pytest --cov=app`

```
79 passed, 79 warnings in 3.90s
```

| Module | Stmts | Miss | Cover | Missing lines |
|---|---|---|---|---|
| `cache.py` | 40 | 0 | 100% | |
| `factory.py` | 15 | 0 | 100% | |
| `interface.py` | 13 | 0 | 100% | |
| `models.py` | 32 | 0 | 100% | |
| `seed_prices.py` | 8 | 0 | 100% | |
| `simulator.py` | 139 | 3 | 98% | 149 (duplicate guard), 268-269 (exception log) |
| `massive_client.py` | 67 | 4 | 94% | 85-87 (`_poll_loop`), 125 (`_fetch_snapshots`) |
| `stream.py` | 36 | 24 | **33%** | the route and the whole generator |
| **Total** | 356 | 31 | **91%** | |

- **Lint:** `ruff check app/ tests/` reports no issues.
- **Warnings:** all 79 come from `tests/conftest.py`, which overrides the `event_loop_policy`
  fixture with `asyncio.DefaultEventLoopPolicy()`. That class is deprecated and is due to be
  removed in Python 3.16 (see L6).
- **Interpreter:** uv picked **Python 3.14.8**. `requires-python = ">=3.12"` and there is no
  `.python-version`, but the Dockerfile plan uses 3.12. So local tests and the container run
  different Pythons (see L7).
- The 94% Massive coverage looks good, but the covered lines run against mocks that do not
  behave like the real models (H1).

### Extra verification done for this review (not part of the suite)

| Check | Result |
|---|---|
| Real `massive.rest.models.TickerSnapshot.from_dict(...)` through `_poll_once` | **Rejected**: `'LastTrade' object has no attribute 'timestamp'`. Cache stays empty |
| Snapshot after the daily reset (only `prevDay`) | **Rejected**: `'NoneType' object has no attribute 'price'` |
| `LastTrade` fields in `massive` 2.2.0 | `sip_timestamp`, `participant_timestamp`, `trf_timestamp`, `price`, ... **no `timestamp`** |
| Ticker removed while a Massive poll is running | **Comes back** in the cache after the poll returns, even though the source no longer tracks it |
| `create_stream_router()` called twice | Returns the **same** router object with `/api/stream/prices` registered **twice** |
| Live server (`uvicorn` + simulator) + `curl -N /api/stream/prices` | `retry: 1000`, then one `data:` frame per ~500ms with all nine fields per ticker. Headers are correct |
| Std dev of GBM log returns vs `sigma*sqrt(dt)` (20k steps, no events) | ratio **1.003** |
| Sample correlation AAPL–GOOGL / AAPL–TSLA | **0.607** / **0.294** (targets 0.6 / 0.3) |
| Cholesky with 70 tickers (10 seeded + 60 unknown) | Succeeds |

---

## 3. Findings

Severity: **High** = wrong behavior a user will hit; **Medium** = a PLAN.md requirement that is
missing or will break integration; **Low** = robustness, consistency or cleanup.

### High

#### H1. Massive source never writes a real price (`massive_client.py:101-103`)

```python
price = snap.last_trade.price
timestamp = snap.last_trade.timestamp / 1000.0   # LastTrade has no `timestamp`
```

`massive`'s `LastTrade` has `sip_timestamp` (in **nanoseconds**), not `timestamp` (in milliseconds).
Every snapshot raises `AttributeError`. The `except (AttributeError, TypeError)` treats it as one
malformed snapshot and skips it, so every ticker is skipped on every poll. The only sign is a
warning in the log per ticker per poll. Trades then fail with "no price available" and the
watchlist shows `null` prices.

**Fix:** use the `snapshot_timestamp()` helper from `MARKET_DATA_DESIGN.md` §9.3
(`last_trade.sip_timestamp / 1e9`, else `updated / 1e9`). Change the tests to build snapshots with
`TickerSnapshot.from_dict(...)` (see T1) so this cannot come back.

#### H2. Missing `last_trade` drops the ticker instead of falling back (`massive_client.py:101`)

Snapshot data is cleared daily at 9:00 PM ET (`MASSIVE_API.md` §3). Until it refills,
`last_trade` is `None` and the ticker is skipped, even though `prevDay.c` / `day.c` / `min.c` are
present. **Fix:** use `snapshot_price()` with the fallback order
`last_trade.price → min.close → day.close → prev_day.close`.

#### H3. Free Massive keys get no data at all

PLAN.md §6 describes the free tier as "poll every 15 seconds". But per `MASSIVE_API.md` §2, Basic
(free) keys cannot call the snapshot endpoint: it returns 403 `NOT_AUTHORIZED`. The current code
logs "Massive poll failed" every 15s forever. A student who signs up for a free key gets an app
with no prices and no clear reason. **Fix:** use the EOD fallback mode in `MARKET_DATA_DESIGN.md`
§9.1/§9.3 (grouped daily closes, hourly). Also log one clear warning explaining the switch.

### Medium

#### M1. `normalize_ticker()` / `TICKER_PATTERN` not implemented

PLAN.md §6 requires uppercase tickers matching `^[A-Z.]{1,10}$`. The design puts this in
`app/market/tickers.py` and exports it from `app.market`. It does not exist yet. Without it,
normalization is inconsistent between the two sources:

- `MassiveDataSource.add_ticker` uppercases and strips.
- `SimulatorDataSource.add_ticker("pypl")` tracks `"pypl"` as-is (verified). It would then stream
  and cache under a lowercase key, separate from `"PYPL"`.

**Fix:** add `tickers.py` as designed, have every API entry point use it, and remove the
`.upper().strip()` from the Massive source, so normalization happens in one place only.

#### M2. Massive `add_ticker` does not price the new ticker (`massive_client.py:66-70`)

PLAN.md §9 runs watchlist changes before trades "so a ticker added in the same response has a
price before it is traded". With the simulator that works, because `add_ticker` writes to the
cache immediately. With Massive the new ticker has no price for up to 15s (verified: still `None`
after `add_ticker`). So "add PYPL and buy 5" in chat fails with "no price available for PYPL".
The `MarketDataSource` interface docstring also says only "the next update cycle". **Fix:** in
snapshot mode do a one-ticker poll (`_poll_once([ticker])`). In EOD mode write the stored close.

#### M3. `create_stream_router` reuses a module-level router (`stream.py:17,26`)

The factory adds its route to a single global `router` (open since the previous review, §3.6).
I verified that calling it twice returns the same object with the route registered twice. The
first registration's closure is bound to the **first** cache. So a test or app that builds a
second cache gets data from the wrong one. **Fix:** build `APIRouter(...)` inside the factory.

#### M4. Removal race in Massive polling resurrects removed tickers (`massive_client.py:97-109`)

The snapshot request runs in a worker thread. If `remove_ticker("X")` runs while it is in flight,
the result loop still calls `cache.update("X", ...)`. "X" then sits in the cache and streams over
SSE with no source updating it. This was verified with a delayed fetch. **Fix:** skip snapshots
whose ticker is no longer in `self._tickers` (design §9.3).

#### M5. SSE stream has no tests (`stream.py`, 33% coverage)

The stream is the main consumer of the cache and the frontend's only data feed, and nothing
covers the generator: the `retry` frame, the change detection, the frame format, or the
disconnect exit. The design's refactor (`price_events(cache, is_disconnected, ...)` taking a
callable) makes it testable without an HTTP server. Add the tests in design §14.5.

### Low

#### L1. `PriceCache.remove()` does not bump `version` (`cache.py:62-65`)

SSE sends a frame only when `version` changes. A removal on its own does not trigger one. With the
simulator the next tick 0.5s later covers it. With Massive (15s), or an empty cache after the last
removal, the removed ticker stays on the client until the next poll. The last removal never
produces a frame at all, because `get_all()` is empty and the generator skips empty payloads.
**Fix:** bump `version` in `remove()`. For the empty case, send `data: {}` so clients clear their
last ticker.

#### L2. `version` is read without the lock (`cache.py:67-70`)

This is harmless on GIL builds and was already noted in the previous review. Python 3.14 is what uv
picked here, and free-threaded builds exist, so read it under the lock for consistency (design §15
#6).

#### L3. Duplicate `SimulatorDataSource.add_ticker` writes a flat tick (`simulator.py:242-249`)

`GBMSimulator.add_ticker` is a no-op for a tracked ticker, but the source still calls
`cache.update` with the simulator's current price. Since the last tick already wrote that price,
`previous_price` equals `price`, and the tick-to-tick `change` / `direction` reset to flat (no
flash) until the next tick. That matters because the design's `track()` helper calls `add_ticker`
on every buy. **Fix:** return early if the ticker is already tracked.

#### L4. Simulator randomness can't be seeded

The simulator uses global `np.random` for the normals and `random` for events and invented prices,
so tests cannot be deterministic. Accept an optional `np.random.Generator` (design §15 #8,
`MARKET_SIMULATOR.md` §9).

#### L5. `PriceUpdate.session_open` is optional, unlike the design

The design (`MARKET_INTERFACE.md` §3, design §4) makes `session_open` a required field. The code
makes it `float | None = None`. It patches over `None` in three places: `to_dict()` falls back to
`price`, `session_change_percent` returns 0, and `cache.update` re-derives it when it is falsy.
Behavior is correct because the cache always sets it. But a hand-built `PriceUpdate` silently
reports 0% change, and the falsy check (`prev.session_open and ...`) would treat a 0.0 open as
missing. This is acceptable as is. Consider making the field required now, before other modules
start constructing `PriceUpdate`s.

#### L6. Deprecated loop policy fixture in `tests/conftest.py`

The fixture produces 79 `DeprecationWarning`s and will break on Python 3.16. It also does nothing:
the default policy is already the default. **Fix:** delete the fixture.

#### L7. Python version not pinned

uv selected 3.14 locally, while Docker will use 3.12. **Fix:** add `backend/.python-version` with
`3.12` so tests run on the same interpreter as the container.

#### L8. Smaller cleanups

- `cache.py:30`: `timestamp or time.time()` replaces a legitimate `0.0`. Use `is None`.
- `simulator.py:188`: the comment "TSLA is in tech set" is wrong. TSLA is not in
  `CORRELATION_GROUPS["tech"]`. The special case is still needed because TSLA is otherwise
  "cross-sector", but the comment misleads.
- `simulator.py:41` and `MARKET_SIMULATOR.md` §3 say the Cholesky rebuild is "O(n^2)" / "O(n^3)".
  Building the matrix is O(n²) and the factorization is O(n³). Both are trivial at this n.
- `massive_client.py:125`: `_fetch_snapshots` passes the live `self._tickers` list to a worker
  thread while `add_ticker` may append to it on the event loop. Pass a copy.
- `stream.py:86-87`: the generator swallows `CancelledError`. It works, but re-raising (or just
  letting it propagate) is the asyncio convention and avoids masking shutdown.
- SSE has no keep-alive comment. With Massive EOD mode or an empty watchlist the connection can
  sit idle long enough for a proxy to close it. Add the 15s `: keep-alive` heartbeat from design
  §11.
- `pyproject.toml`: `rich` is a runtime dependency but only `market_data_demo.py` uses it. Move it
  to the `dev` extra to slim the image (the demo then runs with `uv run --extra dev`).
- `start()` called twice on either source leaves the first background task orphaned. The
  interface documents this as undefined behavior, but a cheap guard (`if self._task: return` or
  raise) would remove the footgun.

---

## 4. Test Suite Quality

Strengths: fast (≈4s), well named, independent, covers the cache, model math and simulator
add/remove/Cholesky thoroughly, and includes the new `session_open` cases.

Gaps:

| # | Gap | Why it matters |
|---|---|---|
| T1 | Massive tests use `MagicMock` snapshots | Mocks accept `last_trade.timestamp`, which is exactly why H1 went unnoticed. Use `TickerSnapshot.from_dict(...)` built from the JSON in `MASSIVE_API.md` (normal case, missing `lastTrade`, `prevDay` only) |
| T2 | No tests for 403 `NOT_AUTHORIZED` → EOD mode, removal race, or add-then-priced | These cover H3, M4 and M2 |
| T3 | No SSE tests | M5 |
| T4 | No statistical GBM tests | The checks in §2 (vol ratio, sector correlation) should be permanent tests with a seeded RNG (needs L4) and `event_probability=0` |
| T5 | `test_exception_resilience` never injects an exception | It only checks that the task is alive. Make `step()` raise once and check that the loop keeps updating |
| T6 | `test_custom_event_probability` asserts nothing | Assert that every tick moves ≥2% when `event_probability=1.0` |
| T7 | No test for duplicate `SimulatorDataSource.add_ticker` keeping direction | L3 |
| T8 | Timing-based async tests (`sleep(0.05)`, expecting >2 updates at 10ms) | Could be flaky on a loaded CI runner. Use generous margins, or poll until a condition holds |

---

## 5. What Is Done Well

- **Clean architecture.** A strategy-pattern ABC, a single cache as the source of truth, and no
  consumer coupling to the source. The rest of the backend can integrate exactly as described in
  `MARKET_DATA_DESIGN.md` §13.
- **Correct GBM.** Itô-corrected drift, full-precision internal state with rounding only on output
  (so rounding never compounds), and correlated draws via Cholesky. The statistics match the
  targets closely (§2).
- **`session_open` is done right in the cache.** It is carried forward, rounded consistently,
  reset on removal, and included in `to_dict()`, so the SSE frame matches PLAN.md §6 field for
  field.
- **Resilient background loops.** Simulator errors are logged with a traceback and the loop keeps
  going. Massive errors never kill the poller.
- **The cache has data immediately on start.** Both sources fill it before `start()` returns, so
  the first SSE frame and the first trade have prices.
- **Correct SSE details:** `retry: 1000`, `X-Accel-Buffering: no`, `Cache-Control: no-cache`, and
  version-based batching that gives one frame per tick per client.
- **The blocking Massive client runs in a thread** (`asyncio.to_thread`), so it never blocks the
  event loop.

---

## 6. Recommended Actions (in order)

1. **Fix Massive** (H1, H2, H3, M2, M4) by adopting `massive_client.py` from
   `MARKET_DATA_DESIGN.md` §9.3, and rewrite `test_massive.py` with real `TickerSnapshot` models
   (T1, T2). If possible, do a manual check with a real key (design §14.7).
2. **Add `tickers.py` / `normalize_ticker`** and export it (M1). Downstream API routes depend on it.
3. **Refactor `stream.py`** (router built inside the factory, testable generator, heartbeat) and
   add SSE tests (M3, M5, L8).
4. **Cache tweaks:** `remove()` bumps `version`, `version` is read under the lock, `timestamp is
   None` (L1, L2, L8).
5. **Simulator tweaks:** injectable RNG, early return on duplicate add, statistical tests (L3, L4,
   T4–T7).
6. **Housekeeping:** delete the conftest fixture, pin Python 3.12, move `rich` to dev (L6, L7,
   L8).
7. **D1 — Docs:** update `MARKET_DATA_SUMMARY.md` (status, test count 73 → 79, open items) and
   `backend/CLAUDE.md` (add `normalize_ticker` once it exists).

Items 1–3 should be done before the portfolio/chat backend work starts, because trade execution and
the watchlist API rely on normalized tickers and on newly added tickers being priced immediately.
The simulator-only path is usable as-is in the meantime.

---

## 7. Resolution (2026-12-21)

All findings above have been addressed. **145 tests pass with 99% coverage** (one defensive
guard in `simulator.py` is uncovered). `ruff check` and `ruff format --check` are clean, and the
suite runs warning-free (`-W error`) on Python 3.12.

| Finding | Resolution |
|---|---|
| H1 | `snapshot_timestamp()` reads `last_trade.sip_timestamp` (ns → s), else `updated` |
| H2 | `snapshot_price()` falls back `last_trade.price → min.close → day.close → prev_day.close`, skipping zeros |
| H3 | A 403 `NOT_AUTHORIZED` switches to `eod` mode: `latest_daily_closes()` walks back up to 5 days, refreshed every `eod_interval` (1h) |
| M1 | New `app/market/tickers.py` with `normalize_ticker` / `TICKER_PATTERN`, exported from `app.market`. Massive no longer uppercases on its own |
| M2 | Massive `add_ticker` fetches the new ticker immediately in snapshot mode and uses the in-memory close in EOD mode |
| M3 | `create_stream_router` builds a new `APIRouter` per call |
| M4 | Snapshot results for tickers removed mid-request are dropped |
| M5 | New `tests/market/test_stream.py` covers the generator and the real ASGI route; `stream.py` is now at 100% |
| L1 | `remove()` bumps `version`. After data has been sent once, an empty cache sends `data: {}` |
| L2 | `version` is read under the lock |
| L3 | `SimulatorDataSource.add_ticker` returns early for a tracked ticker |
| L4 | `rng: np.random.Generator` on `GBMSimulator` / `SimulatorDataSource` drives all randomness. The event draw is vectorized, and the loop sleeps before the first step |
| L5 | `PriceUpdate.session_open` is now a required field |
| L6 | Deprecated `event_loop_policy` fixture removed |
| L7 | `backend/.python-version` pins 3.12 |
| L8 | `timestamp is None` check; stale TSLA and complexity comments fixed; the poll gets a copy of the ticker list; `CancelledError` is no longer swallowed; 15s `: keep-alive` heartbeat added; `rich` moved to the `dev` extra; a second `start()` raises `RuntimeError` |
| T1–T8 | Massive tests use real `TickerSnapshot` / `GroupedDailyAgg` models. New tests cover EOD mode, the removal race, add-then-priced, seeded GBM statistics, a real injected step failure, the ≥2% event check and the duplicate add. Timing tests poll for a condition instead of using fixed sleeps |
| D1 | `MARKET_DATA_SUMMARY.md` and `backend/CLAUDE.md` updated; the design docs' change lists are marked implemented |

End-to-end check on a live `uvicorn` server with the simulator: `retry: 1000`, then full-state
frames. `add_ticker("PYPL")` was priced before it returned and appeared in the next frame.
Removing the last ticker produced `data: {}`.

Not yet verified: polling against a real Massive key (design §14.7). The tracked-ticker helpers
and lifespan wiring (design §13) belong to the app layer and are not part of this package.
