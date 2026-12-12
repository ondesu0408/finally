# Massive API Reference (formerly Polygon.io)

Reference for the parts of the Massive REST API that FinAlly uses to get current and end-of-day
prices for many US stock tickers at once. Researched 2026-12-12 against the official docs at
`massive.com/docs` and the installed Python client `massive` 2.2.0.

Polygon.io rebranded as Massive on 2025-10-30. The API itself is unchanged: same paths, same JSON.
`api.polygon.io` still answers, but new code should use `api.massive.com` and the `massive` package
(the old `polygon-api-client` package is superseded).

## 1. Basics

| Item | Value |
|---|---|
| Base URL | `https://api.massive.com` |
| Auth (preferred) | Header `Authorization: Bearer <MASSIVE_API_KEY>` (what the Python client sends) |
| Auth (alternative) | Query parameter `?apiKey=<MASSIVE_API_KEY>` |
| Get a key | https://massive.com/dashboard/keys |
| Python client | `uv add massive` -> `from massive import RESTClient` |
| Client env var | `RESTClient()` reads `MASSIVE_API_KEY` automatically if `api_key` is not passed |
| Errors | Non-200 -> `massive.exceptions.BadResponse(<response body>)`; missing key -> `AuthError` |

The client retries 5xx/429 responses 3 times by default (`retries=3`) and uses 10s connect/read
timeouts. It is **synchronous** (urllib3): call it from asyncio with `asyncio.to_thread(...)`.

## 2. Plans, Rate Limits, Data Freshness

What each Stocks plan gets, per endpoint (from the "Plan Access" tables in the docs):

| Endpoint | Basic (free) | Starter | Developer | Advanced |
|---|---|---|---|---|
| Full market / single ticker snapshot (`/v2/snapshot/...`) | **not included** | 15-min delayed | 15-min delayed | real-time |
| Unified snapshot (`/v3/snapshot`) | **not included** | 15-min delayed | 15-min delayed | real-time |
| Last trade (`/v2/last/trade/{t}`) | not included | not included | 15-min delayed | real-time |
| Previous day bar (`/v2/aggs/ticker/{t}/prev`) | end-of-day | 15-min delayed | 15-min delayed | real-time |
| Daily market summary (`/v2/aggs/grouped/...`) | end-of-day | 15-min delayed | 15-min delayed | real-time |
| Daily ticker summary (`/v1/open-close/{t}/{date}`) | end-of-day | 15-min delayed | 15-min delayed | real-time |
| Custom bars (`/v2/aggs/ticker/{t}/range/...`) | end-of-day | 15-min delayed | 15-min delayed | real-time |

Historical depth for bars: Basic 2 years, Starter 5, Developer 10, Advanced all (back to 2003-09-10).

Rate limits (from the pricing pages; the official page renders client-side, so verify there):
- **Basic (free): 5 requests/minute.** Exceeding it returns HTTP 429.
- **Paid plans: unlimited requests** (stay under ~100 req/s as a courtesy).

**The key consequence for FinAlly:** a free key cannot call the snapshot endpoints at all (the
response is HTTP 403 with `"status": "NOT_AUTHORIZED"`). With a free key the best available data is
end-of-day bars. See §6 and `MARKET_INTERFACE.md` for how the backend handles both cases.

Timestamp units differ by endpoint — a common source of bugs:

| Field | Unit |
|---|---|
| Snapshot `lastTrade.t`, `lastQuote.t`, `updated` | **nanoseconds** |
| Last trade `t`, `f`, `y` | **nanoseconds** |
| Aggregate bar `t` (prev, grouped, custom bars, snapshot `min.t`) | milliseconds |

## 3. Full Market Snapshot — the main endpoint (paid plans)

Current price data for many tickers in **one request**. This is what the FinAlly poller calls.

```
GET /v2/snapshot/locale/us/markets/stocks/tickers?tickers=AAPL,MSFT,TSLA
```

| Param | Type | Notes |
|---|---|---|
| `tickers` | comma-separated string | Case-sensitive. Omit/empty = the whole market (10,000+ tickers, large) |
| `include_otc` | bool | Default `false` |

Response (trimmed):

```json
{
  "status": "OK",
  "count": 1,
  "tickers": [
    {
      "ticker": "AAPL",
      "todaysChange": 1.23,
      "todaysChangePerc": 0.65,
      "updated": 1765400000123456789,
      "day":     {"o": 189.1, "h": 191.0, "l": 188.7, "c": 190.4, "v": 51234567, "vw": 190.02},
      "prevDay": {"o": 187.0, "h": 189.5, "l": 186.9, "c": 189.17, "v": 48765432, "vw": 188.3},
      "min":     {"o": 190.3, "h": 190.5, "l": 190.2, "c": 190.45, "v": 120000, "av": 51234567, "t": 1765399980000, "n": 950},
      "lastTrade": {"p": 190.5, "s": 100, "t": 1765400000123456789, "x": 11, "c": [14, 41], "i": "71675577320245"},
      "lastQuote": {"P": 190.51, "S": 2, "p": 190.49, "s": 3, "t": 1765400000100000000}
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `lastTrade.p` | Last trade price — the best "current price" |
| `lastTrade.t` | SIP timestamp of that trade, **ns** |
| `min.c` | Close of the most recent minute bar |
| `day.o` / `day.c` | Today's open / latest close-so-far (`day` is zeroed before the session opens) |
| `prevDay.c` | Previous session's close |
| `todaysChange`, `todaysChangePerc` | Change vs `prevDay.c` |
| `lastQuote.p` / `lastQuote.P` | Bid / ask |

Notes:
- Snapshot data is **cleared daily before the overnight session opens at 9:00 PM ET** and refills as
  exchanges report. Right after the reset, fields can be missing or zero: always have a fallback
  (`lastTrade.p` -> `min.c` -> `day.c` -> `prevDay.c`).
- Unknown/invalid symbols are silently absent from `tickers`; there is no per-ticker error.

Python:

```python
from massive import RESTClient
from massive.rest.models import SnapshotMarketType

client = RESTClient(api_key="...")  # or RESTClient() to read MASSIVE_API_KEY

snapshots = client.get_snapshot_all(
    market_type=SnapshotMarketType.STOCKS,  # or "stocks"
    tickers=["AAPL", "MSFT", "TSLA"],       # list is joined with commas by the client
)
for snap in snapshots:                       # list[TickerSnapshot]
    trade = snap.last_trade                  # LastTrade | None
    price = trade.price if trade else None
    ts_seconds = trade.sip_timestamp / 1e9 if trade else None  # ns -> s
    print(snap.ticker, price, ts_seconds, snap.prev_day.close, snap.todays_change_percent)
```

Python model attribute names (`massive.rest.models`), mapped from the JSON keys:

| Model | Attributes |
|---|---|
| `TickerSnapshot` | `ticker`, `day: Agg`, `prev_day: Agg`, `min: MinuteSnapshot`, `last_trade: LastTrade`, `last_quote: LastQuote`, `todays_change`, `todays_change_percent`, `updated` |
| `LastTrade` | `price`, `size`, `sip_timestamp` (ns), `participant_timestamp`, `exchange`, `conditions`, `id` |
| `Agg` | `open`, `high`, `low`, `close`, `volume`, `vwap`, `timestamp` |
| `MinuteSnapshot` | `open`, `high`, `low`, `close`, `volume`, `accumulated_volume`, `vwap`, `timestamp` (ms) |
| `LastQuote` | `bid_price`, `bid_size`, `ask_price`, `ask_size`, `sip_timestamp` |

> `LastTrade` has **no `timestamp` attribute** — it is `sip_timestamp`, in nanoseconds. Reading
> `snap.last_trade.timestamp` raises `AttributeError`.

Single ticker variant (same object, one ticker): `GET /v2/snapshot/locale/us/markets/stocks/tickers/{ticker}`
-> `client.get_snapshot_ticker("stocks", "AAPL")`.

## 4. Unified Snapshot (paid plans, alternative)

`GET /v3/snapshot?ticker.any_of=AAPL,MSFT&type=stocks` — newer, cross-asset, up to 250 tickers per
page, paginated (`limit` max 250). Each result has `last_trade` (with `sip_timestamp`, ns),
`session` (`open`, `close`, `change`, `change_percent`, `previous_close`, ...) and `market_status`
(`open`, `closed`, `early_trading`, `late_trading`, `overnight_trading`).

```python
for s in client.list_universal_snapshots(type="stocks", ticker_any_of=["AAPL", "MSFT"], limit=250):
    print(s.ticker, s.last_trade.price if s.last_trade else None, s.session.previous_close)
```

FinAlly uses the v2 full market snapshot instead: one non-paginated call and a flatter shape.

## 5. End-of-Day Endpoints (all plans, including free)

### Daily market summary (grouped daily) — all tickers, one day, one request

```
GET /v2/aggs/grouped/locale/us/market/stocks/{YYYY-MM-DD}?adjusted=true
```

Returns OHLC for **every** US stock for that date in one call — the most rate-limit-friendly way to
get EOD prices for many tickers on the free plan. Non-trading days (and today before data is ready)
return `resultsCount: 0`.

```json
{"status": "OK", "resultsCount": 10950, "adjusted": true,
 "results": [{"T": "AAPL", "o": 189.1, "h": 191.0, "l": 188.7, "c": 190.4, "v": 51234567, "vw": 190.02, "t": 1765400400000, "n": 612345}]}
```

```python
from datetime import date, timedelta

def latest_daily_closes(client: RESTClient, max_days_back: int = 5) -> dict[str, float]:
    """Close prices for every ticker on the most recent trading day with data."""
    day = date.today()
    for _ in range(max_days_back):
        bars = client.get_grouped_daily_aggs(day.isoformat(), adjusted=True)
        if bars:
            return {bar.ticker: bar.close for bar in bars}
        day -= timedelta(days=1)
    return {}
```

Each loop iteration is one request; over a weekend it may take 3, which fits in 5/minute.

### Previous day bar — one ticker

```
GET /v2/aggs/ticker/{ticker}/prev
```
```json
{"ticker": "AAPL", "status": "OK", "resultsCount": 1,
 "results": [{"T": "AAPL", "o": 187.0, "h": 189.5, "l": 186.9, "c": 189.17, "v": 48765432, "vw": 188.3, "t": 1765314000000}]}
```
```python
prev = client.get_previous_close_agg("AAPL")   # list[PreviousCloseAgg]
print(prev[0].close, prev[0].timestamp)        # timestamp in ms
```

One request per ticker, so 10 tickers = 2 minutes of a free quota. Prefer grouped daily.

### Daily ticker summary — one ticker, one date, includes pre/after-hours

```
GET /v1/open-close/{ticker}/{YYYY-MM-DD}
```
```json
{"status": "OK", "symbol": "AAPL", "from": "2026-12-11", "open": 189.1, "high": 191.0,
 "low": 188.7, "close": 190.4, "volume": 51234567, "preMarket": 188.9, "afterHours": 190.6}
```
```python
oc = client.get_daily_open_close_agg("AAPL", "2026-12-11")
print(oc.open, oc.close, oc.pre_market, oc.after_hours)
```

### Custom bars — history for charts (not used by FinAlly today)

```
GET /v2/aggs/ticker/{ticker}/range/{multiplier}/{timespan}/{from}/{to}?adjusted=true&sort=asc&limit=5000
```
```python
bars = client.get_aggs("AAPL", 1, "day", "2026-11-01", "2026-12-11")      # list[Agg]
for bar in client.list_aggs("AAPL", 5, "minute", "2026-12-11", "2026-12-11"):  # auto-paginates
    print(bar.timestamp, bar.close)                                            # ms
```

Note: since 2026-12-07 a daily bar's `t` is 9:00 PM ET on the evening before its date (when that
day's overnight session opens).

## 6. Choosing Endpoints for FinAlly

| Situation | Endpoint | Calls per poll | Poll interval |
|---|---|---|---|
| Paid key (Starter+) | Full market snapshot with `tickers=` | 1 | 15s default (2-5s is fine; data is 15-min delayed below Advanced) |
| Free key (Basic) | Grouped daily for latest trading day | 1 (+ up to 4 to find the day) | Hourly is plenty; the data is end-of-day |

Detecting the plan: call the snapshot once; a `BadResponse` whose body contains `NOT_AUTHORIZED`
means the key has no snapshot access, so fall back to grouped daily.

```python
from massive.exceptions import BadResponse

try:
    snapshots = client.get_snapshot_all("stocks", tickers=["AAPL"])
    mode = "snapshot"
except BadResponse as e:
    if "NOT_AUTHORIZED" not in str(e):
        raise
    mode = "eod"
```

Picking a price from a snapshot (fields can be empty right after the daily reset):

```python
def snapshot_price(snap) -> float | None:
    """Best available current price from a TickerSnapshot."""
    candidates = [
        snap.last_trade.price if snap.last_trade else None,
        snap.min.close if snap.min else None,
        snap.day.close if snap.day else None,
        snap.prev_day.close if snap.prev_day else None,
    ]
    return next((p for p in candidates if p), None)


def snapshot_timestamp(snap) -> float | None:
    """Unix seconds of the last trade, else of the snapshot update."""
    ns = (snap.last_trade.sip_timestamp if snap.last_trade else None) or snap.updated
    return ns / 1e9 if ns else None
```

## 7. Raw HTTP Example (no client library)

```bash
curl -s -H "Authorization: Bearer $MASSIVE_API_KEY" \
  "https://api.massive.com/v2/snapshot/locale/us/markets/stocks/tickers?tickers=AAPL,MSFT" | jq '.tickers[] | {ticker, price: .lastTrade.p}'

curl -s "https://api.massive.com/v2/aggs/grouped/locale/us/market/stocks/2026-12-11?adjusted=true&apiKey=$MASSIVE_API_KEY" | jq '.resultsCount'
```

## 8. Out of Scope

- **WebSockets** (`massive.WebSocketClient`, `wss://socket.massive.com/stocks`): true streaming, but
  real-time requires Advanced and adds connection management. PLAN.md specifies REST polling.
- Options, forex, crypto, indices, fundamentals, reference data.

## Sources

- Full market snapshot: https://massive.com/docs/rest/stocks/snapshots/full-market-snapshot
- Single ticker snapshot: https://massive.com/docs/rest/stocks/snapshots/single-ticker-snapshot
- Unified snapshot: https://massive.com/docs/rest/stocks/snapshots/unified-snapshot
- Daily market summary, daily ticker summary, previous day bar, custom bars, last trade:
  https://massive.com/docs/rest/llms.txt (index of all `/docs/rest/stocks/...` pages)
- Pricing: https://massive.com/pricing?product=stocks
- Python client source: `backend/.venv/lib/python3.12/site-packages/massive/` (v2.2.0)
