# FinAlly Backend

FastAPI backend for the FinAlly AI Trading Workstation.

## Structure

- `app/main.py` - App factory, lifespan, snapshot task, error shape, static files
- `app/routes/` - REST endpoints: portfolio, watchlist, health
- `app/services/` - Trading and watchlist logic shared by routes and chat
- `app/chat/` - LLM chat assistant
- `app/market/` - Market data: simulator, Massive client, price cache, SSE stream
- `db/` - SQLite schema, seed data and queries
- `tests/` - Mirrors the above

## Running

```bash
uv sync --extra dev
uv run uvicorn app.main:app --reload --timeout-graceful-shutdown 3
```

The timeout matters: without it, uvicorn waits for open SSE connections forever on shutdown.

## Tests and Lint

```bash
uv run --extra dev pytest
uv run --extra dev pytest --cov
uv run --extra dev ruff check .
```

## Environment Variables

Read from `.env` in the project root; variables that are already set take precedence.

- `OPENROUTER_API_KEY` - Required for chat, unless `LLM_MOCK=true`
- `LLM_MOCK` - `true` for deterministic chat responses
- `MASSIVE_API_KEY` - Optional. Real market data; otherwise the simulator is used
- `DB_PATH` - Optional. SQLite file, default `<project root>/db/finally.db`
