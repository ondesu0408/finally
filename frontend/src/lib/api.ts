import type { ChatMessage, ChatResponse, Portfolio, Side, Snapshot, Trade, WatchlistItem } from "./types";

/** Call the API and return its JSON; failures throw an Error with user-facing text. */
async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  }).catch(() => {
    throw new Error("Cannot reach the server. Check that FinAlly is running.");
  });
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}));
    throw new Error(detail ?? `Request failed with status ${response.status}`);
  }
  return response.json();
}

export const api = {
  portfolio: () => request<Portfolio>("/portfolio"),
  history: () => request<Snapshot[]>("/portfolio/history"),
  trade: (ticker: string, side: Side, quantity: number) =>
    request<{ trade: Trade; portfolio: Portfolio }>("/portfolio/trade", "POST", { ticker, side, quantity }),
  watchlist: () => request<WatchlistItem[]>("/watchlist"),
  addTicker: (ticker: string) => request<{ ticker: string }>("/watchlist", "POST", { ticker }),
  removeTicker: (ticker: string) =>
    request<{ ticker: string }>(`/watchlist/${encodeURIComponent(ticker)}`, "DELETE"),
  chat: (message: string) => request<ChatResponse>("/chat", "POST", { message }),
  chatHistory: () => request<ChatMessage[]>("/chat/history"),
};
