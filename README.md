# FinAlly — AI Trading Workstation

An AI-powered trading terminal: live streaming prices, a simulated $10k portfolio, and an LLM chat assistant that analyzes positions and executes trades in natural language. Built by coding agents as the capstone of an agentic AI coding course.

## Features

- Live prices over SSE with green/red flash animations and sparklines
- Market orders with instant fills, positions table, portfolio heatmap and P&L chart
- AI chat that can trade and manage the watchlist for you
- Dark, data-dense, Bloomberg-style UI

## Stack

One Docker container on port 8000:

- **Frontend**: Next.js static export (TypeScript, Tailwind, Lightweight Charts)
- **Backend**: FastAPI managed with `uv`, SQLite at `db/finally.db`
- **AI**: LiteLLM → OpenRouter (`gpt-oss-120b` on Cerebras) with structured outputs
- **Market data**: GBM simulator by default, Massive (Polygon.io) API if a key is set

## Quick Start

```bash
cp .env.example .env          # add your OPENROUTER_API_KEY
./scripts/start_mac.sh        # Windows: scripts/start_windows.ps1
# open http://localhost:8000
./scripts/stop_mac.sh         # data persists in the finally-data volume
```

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `OPENROUTER_API_KEY` | For chat | LLM access; the app runs without it, only chat fails |
| `MASSIVE_API_KEY` | No | Real market data; omit to use the simulator |
| `LLM_MOCK` | No | `true` for deterministic mock chat responses (tests) |
| `DB_PATH` | No | SQLite path; defaults to `db/finally.db` |

## Development

```bash
cd backend && uv sync --extra dev && uv run pytest
```

E2E tests live in `test/` (Playwright, run from the host with `LLM_MOCK=true`).

## Project Layout

```
frontend/   Next.js app
backend/    FastAPI app, market data, DB schema
planning/   Spec (PLAN.md) and agent docs
test/       Playwright E2E tests
scripts/    Start/stop scripts
db/         SQLite volume mount
```

## Status

Market data (simulator, Massive client, SSE) is complete. The rest of the platform is in progress — see `planning/PLAN.md`.

## License

See [LICENSE](LICENSE).
