# Build Contracts

Shared interfaces for the agent team. PLAN.md is the spec; this file fixes the names it leaves open.
Only the lead edits this file. To change something, message the lead and the affected teammates.

## Ownership

| Teammate (name) | Owns |
|---|---|
| Database Engineer (`db-engineer`) | `backend/db/`, `backend/tests/db/` |
| Backend API Engineer (`api-engineer`) | `backend/app/main.py`, `backend/app/services/`, `backend/app/routes/`, `backend/app/market/`, `backend/pyproject.toml`, `backend/uv.lock`, `backend/tests/` except `db/` and `chat/`, backend docs |
| LLM Engineer (`llm-engineer`) | `backend/app/chat/`, `backend/tests/chat/` |
| Frontend Engineer (`frontend-engineer`) | `frontend/` |
| DevOps Engineer (`devops-engineer`) | `Dockerfile`, `.dockerignore`, `scripts/`, `.env.example`, `.gitignore`, `db/.gitkeep`, root `README.md` |
| Integration Tester (`integration-tester`) | `test/` |

## Database: package `db` (imported as `import db`)

Synchronous stdlib `sqlite3`. Each function opens and closes its own connection. `DB_PATH` is read
from the environment at call time; unset **or empty** means `<project root>/db/finally.db`.
Tickers arrive already normalized. Rows are returned as plain dicts. Money is not rounded here.

```python
USER_ID = "default"

class InsufficientCashError(ValueError): ...
class InsufficientSharesError(ValueError): ...

def init_db() -> None                       # create parent dir, tables, seed if profile missing
def get_cash_balance() -> float
def get_positions() -> list[dict]           # {ticker, quantity, avg_cost}, ordered by ticker
def get_watchlist() -> list[str]            # in the order added
def add_to_watchlist(ticker: str) -> bool   # False if already there
def remove_from_watchlist(ticker: str) -> bool  # False if it was not there
def get_tracked_tickers() -> list[str]      # watchlist ∪ positions, sorted
def apply_trade(ticker: str, side: str, quantity: float, price: float) -> dict
    # One transaction: validate, update cash and position, append to trades.
    # Returns {ticker, side, quantity, price, executed_at}. Raises the errors above
    # with a human-readable message. Does not record a snapshot.
def record_snapshot(total_value: float) -> None
def get_snapshots(limit: int = 1000) -> list[dict]     # {total_value, recorded_at}, most recent N, oldest first
def add_chat_message(role: str, content: str, actions: dict | None = None) -> None
def get_chat_messages(limit: int = 100) -> list[dict]  # {role, content, actions (parsed), created_at}, most recent N, oldest first
```

Timestamps are UTC ISO 8601 ending in `Z`, with microseconds, so text order is time order.

## Services: `app/services/portfolio.py`, `app/services/watchlist.py`

Used by both the REST routes and chat. `cache` is a `PriceCache`, `source` a `MarketDataSource`.
Validation failures raise `ValueError` whose text is the user-facing `detail`.

```python
# portfolio.py
def get_portfolio(cache) -> dict            # exact GET /api/portfolio shape
def record_snapshot(cache) -> None
async def execute_trade(ticker: str, side: str, quantity: float, cache, source) -> dict
    # normalize, validate, fill at cached price, snapshot, untrack if sold out and unwatched
    # returns {ticker, side, quantity, price, executed_at}

# watchlist.py
class NotOnWatchlistError(LookupError): ...
def get_watchlist(cache) -> list[dict]      # exact GET /api/watchlist shape
async def add_ticker(ticker: str, source) -> str      # returns normalized; no-op if present
async def remove_ticker(ticker: str, source) -> str   # raises NotOnWatchlistError; untrack only if not held
```

There is no `await` between reading the price and `db.apply_trade`.

## Chat: `app/chat/`

`from app.chat import create_chat_router`; `create_chat_router(cache, source) -> APIRouter` serves
`POST /api/chat` and `GET /api/chat/history`. LLM calls must not block the event loop.

## App: `app/main.py`

- `create_app() -> FastAPI` and module-level `app`; run from `backend/` with `uv run uvicorn app.main:app`
- Loads `.env` from the project root without overriding variables already set
- Lifespan: `db.init_db()`, start source with `db.get_tracked_tickers()`, start the 30s snapshot task; stop both on shutdown
- All errors are `{"detail": "<string>"}`: request-body validation errors return 400 with a string, not FastAPI's 422 list
- Serves `backend/static/` at `/` if that directory exists (mounted last)

## Docker layout

`/app/backend` (code), `/app/backend/static` (frontend export), `/app/db` (volume). The code must not
be at `/app/db`: the volume would hide it. Image, container name: `finally`. Volume: `finally-data`.

## Frontend

Static export goes to `frontend/out/`. `next dev` proxies to `BACKEND_URL`, default `http://localhost:8000`.

Test ids (`data-testid`), used by unit and E2E tests:

- Header: `total-value`, `cash-balance`, `connection-status` (with `data-status="connected|reconnecting|disconnected"`)
- Watchlist: `watchlist`, `watchlist-row-{T}`, `watchlist-price-{T}`, `watchlist-change-{T}`, `watchlist-remove-{T}`, `watchlist-add-input`, `watchlist-add-button`, `watchlist-error`
- Chart: `main-chart` (with `data-ticker`), `pnl-chart` (with `data-points="<count>"`)
- Heatmap: `heatmap`, `heatmap-empty`, `heatmap-tile-{T}` (with `data-pnl="profit|loss|flat"`)
- Positions: `positions-table`, `position-row-{T}`, `position-qty-{T}`
- Trade bar: `trade-ticker`, `trade-quantity`, `trade-buy`, `trade-sell`, `trade-error`
- Chat: `chat-panel`, `chat-toggle`, `chat-input`, `chat-send`, `chat-loading`, `chat-message-user`, `chat-message-assistant`, `chat-action` (with `data-status="ok|error"`)

## Working rules

- Edit only files you own. Need a change elsewhere? Message the owner.
- No git commits, pushes, stashes or branch switches. The lead handles git.
- Port 8000 is for the Docker container only. For local runs: API 8011 (8001 is another project of the user: do not touch), LLM 8002, frontend's backend 8003, `next dev` 3000. Set `DB_PATH` to a temp file for local runs.
- Stop every server and container you start, and only those. Never print `.env` contents or the API key.
- Bugs: find and prove the root cause before fixing. Work in small validated steps, no overengineering, no emojis.
