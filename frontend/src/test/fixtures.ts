import { vi } from "vitest";
import type { Portfolio, PriceUpdate } from "@/lib/types";

export function tick(ticker: string, price: number, overrides: Partial<PriceUpdate> = {}): PriceUpdate {
  return {
    ticker,
    price,
    previous_price: price,
    timestamp: 1_765_400_000,
    change: 0,
    change_percent: 0,
    direction: "flat",
    session_open: price,
    session_change_percent: 0,
    ...overrides,
  };
}

export const emptyPortfolio: Portfolio = {
  cash_balance: 10_000,
  total_value: 10_000,
  unrealized_pnl: 0,
  positions: [],
};

export const aaplPortfolio: Portfolio = {
  cash_balance: 8_095,
  total_value: 10_000,
  unrealized_pnl: 0,
  positions: [
    {
      ticker: "AAPL",
      quantity: 10,
      avg_cost: 190.5,
      current_price: 190.5,
      market_value: 1_905,
      unrealized_pnl: 0,
      unrealized_pnl_pct: 0,
    },
  ],
};

type Reply = { status?: number; body: unknown };

/** Stub fetch with replies keyed by "METHOD /api/path"; the table may change during a test. */
export function stubApi(replies: Record<string, Reply | Promise<Reply>>) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const { status = 200, body } = await replies[`${init?.method ?? "GET"} ${url}`];
    return new Response(JSON.stringify(body), { status });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
