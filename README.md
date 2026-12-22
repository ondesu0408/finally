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

Requires Docker.

```bash
cp .env.example .env          # add your OPENROUTER_API_KEY
./scripts/start_mac.sh        # macOS/Linux; opens http://localhost:8000
./scripts/stop_mac.sh         # data persists in the finally-data volume
```

On Windows (PowerShell):

```powershell
Copy-Item .env.example .env
powershell -ExecutionPolicy Bypass -File scripts\start_windows.ps1
powershell -ExecutionPolicy Bypass -File scripts\stop_windows.ps1
```

The image is built on first start. After changing code, rebuild with `--build` (Windows: `-Build`). To reset all data, stop the app and run `docker volume rm finally-data`.

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `OPENROUTER_API_KEY` | For chat | LLM access; the app runs without it, only chat fails |
| `MASSIVE_API_KEY` | No | Real market data; omit to use the simulator |
| `LLM_MOCK` | No | `true` for deterministic mock chat responses (tests) |
| `DB_PATH` | No | SQLite path; defaults to `db/finally.db` |

## Development

```bash
cd backend && uv sync --extra dev && uv run uvicorn app.main:app   # API on port 8000
cd frontend && npm install && npm run dev                          # UI on port 3000, proxies /api
```

Tests:

```bash
cd backend && uv run pytest
cd frontend && npm test
docker build -t finally . && cd test && npm install && npx playwright install && npx playwright test
```

## Project Layout

```
frontend/   Next.js app
backend/    FastAPI app, market data, DB schema
planning/   Spec (PLAN.md) and agent docs
test/       Playwright E2E tests
scripts/    Start/stop scripts
db/         SQLite volume mount
```

## License

See [LICENSE](LICENSE).
