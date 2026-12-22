# FinAlly frontend

Next.js (static export), TypeScript, Tailwind CSS and Lightweight Charts.

```bash
npm install
npm run dev        # http://localhost:3000, proxies /api to BACKEND_URL (default http://localhost:8000)
npm run build      # static export in out/, served by FastAPI
npm test           # Vitest and React Testing Library
npm run lint
npm run typecheck
```

- `src/hooks/usePrices.ts`: SSE prices, in-memory history and connection status
- `src/hooks/useAccount.ts`: portfolio, watchlist and value snapshots from the REST API
- `src/lib/`: API client, formatting, live valuation, treemap layout
- `src/components/Terminal.tsx`: page layout and shared state
