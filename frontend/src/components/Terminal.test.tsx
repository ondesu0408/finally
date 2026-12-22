import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { describe, expect, it } from "vitest";
import { FakeEventSource } from "@/test/FakeEventSource";
import { aaplPortfolio, emptyPortfolio, stubApi, tick } from "@/test/fixtures";
import { Terminal } from "./Terminal";

const watched = (...tickers: string[]) => ({
  body: tickers.map((ticker) => ({ ticker, price: 100, session_change_percent: 0 })),
});
const snapshots = (count: number) => ({
  body: Array.from({ length: count }, (_, i) => ({
    total_value: 10_000,
    recorded_at: new Date(1_765_400_000_000 + i * 1000).toISOString(),
  })),
});

/** Render the app against a mutable table of API replies. */
async function renderTerminal(overrides: Parameters<typeof stubApi>[0] = {}) {
  const replies: Parameters<typeof stubApi>[0] = {
    "GET /api/portfolio": { body: emptyPortfolio },
    "GET /api/portfolio/history": snapshots(1),
    "GET /api/watchlist": watched("AAPL", "V"),
    "GET /api/chat/history": { body: [] },
    ...overrides,
  };
  const fetchMock = stubApi(replies);
  const view = render(<Terminal />);
  await screen.findByTestId("watchlist-row-AAPL");
  return { replies, fetchMock, user: userEvent.setup(), ...view };
}

const status = () => screen.getByTestId("connection-status").dataset.status;

describe("connection status", () => {
  it("follows EventSource open, retry and closed states", async () => {
    await renderTerminal();
    const source = FakeEventSource.latest;
    expect(status()).toBe("reconnecting");
    act(() => source.open());
    expect(status()).toBe("connected");
    act(() => source.fail(FakeEventSource.CONNECTING));
    expect(status()).toBe("reconnecting");
    act(() => source.fail(FakeEventSource.CLOSED));
    expect(status()).toBe("disconnected");
  });

  it("leaves one open stream under StrictMode and none after unmount", async () => {
    stubApi({
      "GET /api/portfolio": { body: emptyPortfolio },
      "GET /api/portfolio/history": snapshots(1),
      "GET /api/watchlist": watched("AAPL"),
      "GET /api/chat/history": { body: [] },
    });
    const { unmount } = render(<Terminal />, { wrapper: StrictMode });
    await screen.findByTestId("watchlist-row-AAPL");
    const open = () => FakeEventSource.instances.filter((s) => s.readyState !== FakeEventSource.CLOSED).length;
    expect(FakeEventSource.instances).toHaveLength(2);
    expect(open()).toBe(1);
    unmount();
    expect(open()).toBe(0);
  });
});

describe("live prices", () => {
  it("updates watchlist, header, positions and heatmap from the stream", async () => {
    await renderTerminal({ "GET /api/portfolio": { body: aaplPortfolio } });
    act(() => FakeEventSource.latest.emit({ AAPL: tick("AAPL", 192.24, { session_change_percent: 0.263 }) }));

    expect(screen.getByTestId("watchlist-price-AAPL")).toHaveTextContent("$192.24");
    expect(screen.getByTestId("watchlist-change-AAPL")).toHaveTextContent("+0.26%");
    expect(screen.getByTestId("total-value")).toHaveTextContent("$10,017.40");
    expect(screen.getByTestId("cash-balance")).toHaveTextContent("$8,095.00");
    expect(screen.getByTestId("position-row-AAPL")).toHaveTextContent("+$17.40");
    expect(screen.getByTestId("position-qty-AAPL")).toHaveTextContent("10");
    expect(screen.getByTestId("heatmap-tile-AAPL")).toHaveAttribute("data-pnl", "profit");

    act(() => FakeEventSource.latest.emit({ AAPL: tick("AAPL", 180) }));
    expect(screen.getByTestId("heatmap-tile-AAPL")).toHaveAttribute("data-pnl", "loss");
  });

  it("shows the heatmap empty state without positions", async () => {
    await renderTerminal();
    expect(screen.getByTestId("heatmap-empty")).toBeInTheDocument();
  });
});

describe("watchlist", () => {
  it("selects a ticker for the chart and trade bar", async () => {
    const { user } = await renderTerminal();
    expect(screen.getByTestId("main-chart")).toHaveAttribute("data-ticker", "AAPL");
    await user.click(screen.getByTestId("watchlist-row-V"));
    expect(screen.getByTestId("main-chart")).toHaveAttribute("data-ticker", "V");
    expect(screen.getByTestId("trade-ticker")).toHaveValue("V");
  });

  it("adds a ticker", async () => {
    const { user, replies, fetchMock } = await renderTerminal({ "POST /api/watchlist": { body: { ticker: "PYPL" } } });
    replies["GET /api/watchlist"] = watched("AAPL", "V", "PYPL");
    await user.type(screen.getByTestId("watchlist-add-input"), "pypl");
    await user.click(screen.getByTestId("watchlist-add-button"));
    expect(await screen.findByTestId("watchlist-row-PYPL")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith("/api/watchlist", expect.objectContaining({ body: '{"ticker":"PYPL"}' }));
    expect(screen.getByTestId("watchlist-add-input")).toHaveValue("");
  });

  it("removes the selected ticker and selects the next one", async () => {
    const { user, replies } = await renderTerminal({ "DELETE /api/watchlist/AAPL": { body: { ticker: "AAPL" } } });
    replies["GET /api/watchlist"] = watched("V");
    await user.click(screen.getByTestId("watchlist-remove-AAPL"));
    await waitFor(() => expect(screen.queryByTestId("watchlist-row-AAPL")).not.toBeInTheDocument());
    expect(screen.getByTestId("main-chart")).toHaveAttribute("data-ticker", "V");
  });

  it("shows the API error", async () => {
    const { user } = await renderTerminal({
      "POST /api/watchlist": { status: 400, body: { detail: "invalid ticker: 'BAD1'" } },
    });
    await user.type(screen.getByTestId("watchlist-add-input"), "bad1{Enter}");
    expect(await screen.findByTestId("watchlist-error")).toHaveTextContent("invalid ticker: 'BAD1'");
  });
});

describe("trading", () => {
  it("keeps a ticker typed before the watchlist loads, until a row is clicked", async () => {
    let load!: (value: { body: unknown }) => void;
    const fetchMock = stubApi({
      "GET /api/portfolio": { body: emptyPortfolio },
      "GET /api/portfolio/history": snapshots(1),
      "GET /api/watchlist": new Promise<{ body: unknown }>((resolve) => (load = resolve)),
      "GET /api/chat/history": { body: [] },
      "POST /api/portfolio/trade": { status: 400, body: { detail: "rejected" } },
    });
    const user = userEvent.setup();
    render(<Terminal />);
    await user.type(screen.getByTestId("trade-ticker"), "msft");
    await user.type(screen.getByTestId("trade-quantity"), "10");
    load(watched("AAPL", "V"));
    await screen.findByTestId("watchlist-row-AAPL");
    expect(screen.getByTestId("trade-ticker")).toHaveValue("MSFT");

    await user.click(screen.getByTestId("trade-buy"));
    expect(await screen.findByTestId("trade-error")).toHaveTextContent("rejected");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/portfolio/trade",
      expect.objectContaining({ body: '{"ticker":"MSFT","side":"buy","quantity":10}' }),
    );

    await user.click(screen.getByTestId("watchlist-row-AAPL"));
    expect(screen.getByTestId("trade-ticker")).toHaveValue("AAPL");
    expect(screen.queryByTestId("trade-error")).not.toBeInTheDocument();
  });

  it("replaces the prefilled ticker when typing into the field", async () => {
    const { user } = await renderTerminal();
    act(() => screen.getByTestId("trade-ticker").focus());
    await user.keyboard("msft");
    expect(screen.getByTestId("trade-ticker")).toHaveValue("MSFT");
  });

  it("does not prefill a field that is already focused", async () => {
    let load!: (value: { body: unknown }) => void;
    stubApi({
      "GET /api/portfolio": { body: emptyPortfolio },
      "GET /api/portfolio/history": snapshots(1),
      "GET /api/watchlist": new Promise<{ body: unknown }>((resolve) => (load = resolve)),
      "GET /api/chat/history": { body: [] },
    });
    render(<Terminal />);
    act(() => screen.getByTestId("trade-ticker").focus());
    load(watched("AAPL"));
    await screen.findByTestId("watchlist-row-AAPL");
    expect(screen.getByTestId("trade-ticker")).toHaveValue("");
  });

  it("sends a fractional buy, then refreshes portfolio and value history", async () => {
    const { user, replies, fetchMock } = await renderTerminal({
      "POST /api/portfolio/trade": {
        body: {
          trade: { ticker: "AAPL", side: "buy", quantity: 0.5, price: 190.5, executed_at: "" },
          portfolio: aaplPortfolio,
        },
      },
    });
    replies["GET /api/portfolio"] = { body: aaplPortfolio };
    replies["GET /api/portfolio/history"] = snapshots(2);
    await user.type(screen.getByTestId("trade-quantity"), "0.5");
    await user.click(screen.getByTestId("trade-buy"));

    expect(await screen.findByTestId("position-row-AAPL")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/portfolio/trade",
      expect.objectContaining({ body: '{"ticker":"AAPL","side":"buy","quantity":0.5}' }),
    );
    expect(screen.getByTestId("pnl-chart")).toHaveAttribute("data-points", "2");
    expect(screen.getByTestId("trade-result")).toHaveTextContent("Bought 0.5 AAPL at $190.50");
  });

  it("shows the API error", async () => {
    const { user } = await renderTerminal({
      "POST /api/portfolio/trade": { status: 400, body: { detail: "insufficient shares" } },
    });
    await user.type(screen.getByTestId("trade-quantity"), "5");
    await user.click(screen.getByTestId("trade-sell"));
    expect(await screen.findByTestId("trade-error")).toHaveTextContent("insufficient shares");
  });

  it("rejects an empty quantity without calling the API", async () => {
    const { user, fetchMock } = await renderTerminal();
    await user.click(screen.getByTestId("trade-buy"));
    expect(screen.getByTestId("trade-error")).toHaveTextContent("greater than 0");
    expect(fetchMock).not.toHaveBeenCalledWith("/api/portfolio/trade", expect.anything());
  });
});

describe("chat", () => {
  it("restores stored messages with their action results", async () => {
    await renderTerminal({
      "GET /api/chat/history": {
        body: [
          { role: "user", content: "Buy AAPL", actions: null, created_at: "" },
          {
            role: "assistant",
            content: "On it.",
            actions: {
              trades: [{ ticker: "AAPL", side: "buy", quantity: 10, status: "ok", price: 190.5, error: null }],
              watchlist_changes: [{ ticker: "BAD1", action: "add", status: "error", error: "invalid ticker" }],
            },
            created_at: "",
          },
        ],
      },
    });
    expect(await screen.findByTestId("chat-message-user")).toHaveTextContent("Buy AAPL");
    const [failed, done] = within(screen.getByTestId("chat-message-assistant")).getAllByTestId("chat-action");
    expect(failed).toHaveAttribute("data-status", "error");
    expect(failed).toHaveTextContent("Could not add BAD1: invalid ticker");
    expect(done).toHaveAttribute("data-status", "ok");
    expect(done).toHaveTextContent("Bought 10 AAPL at $190.50");
  });

  it("shows stored history above a message sent before it loads", async () => {
    let load!: (value: { body: unknown }) => void;
    const { user, fetchMock } = await renderTerminal({
      "GET /api/chat/history": new Promise<{ body: unknown }>((resolve) => (load = resolve)),
      "POST /api/chat": { body: { message: "Hello!", trades: [], watchlist_changes: [] } },
    });
    await user.type(screen.getByTestId("chat-input"), "new{Enter}");
    expect(fetchMock).not.toHaveBeenCalledWith("/api/chat", expect.anything());
    load({ body: [{ role: "user", content: "old", actions: null, created_at: "" }] });
    await screen.findByTestId("chat-message-assistant");
    expect(screen.getAllByTestId("chat-message-user").map((node) => node.textContent)).toEqual(["old", "new"]);
  });

  it("shows loading, then the reply, and refreshes the account", async () => {
    let reply!: (value: { body: unknown }) => void;
    const { user, replies } = await renderTerminal({
      "POST /api/chat": new Promise<{ body: unknown }>((resolve) => (reply = resolve)),
    });
    await user.type(screen.getByTestId("chat-input"), "watch PYPL{Enter}");
    expect(screen.getByTestId("chat-message-user")).toHaveTextContent("watch PYPL");
    expect(screen.getByTestId("chat-loading")).toBeInTheDocument();
    expect(screen.getByTestId("chat-send")).toBeDisabled();

    replies["GET /api/watchlist"] = watched("AAPL", "V", "PYPL");
    replies["GET /api/portfolio/history"] = snapshots(3);
    reply({
      body: {
        message: "Adding PYPL.",
        trades: [],
        watchlist_changes: [{ ticker: "PYPL", action: "add", status: "ok", error: null }],
      },
    });
    expect(await screen.findByTestId("chat-message-assistant")).toHaveTextContent("Added PYPL to watchlist");
    expect(await screen.findByTestId("watchlist-row-PYPL")).toBeInTheDocument();
    expect(screen.getByTestId("pnl-chart")).toHaveAttribute("data-points", "3");
    await waitFor(() => expect(screen.queryByTestId("chat-loading")).not.toBeInTheDocument());
  });

  it("shows the API detail when the call fails", async () => {
    const { user } = await renderTerminal({
      "POST /api/chat": { status: 503, body: { detail: "OPENROUTER_API_KEY is not set" } },
    });
    await user.type(screen.getByTestId("chat-input"), "hi{Enter}");
    expect(await screen.findByTestId("chat-error")).toHaveTextContent("OPENROUTER_API_KEY is not set");
    expect(screen.queryByTestId("chat-loading")).not.toBeInTheDocument();
  });

  it("collapses and reopens with the conversation intact", async () => {
    const { user } = await renderTerminal({
      "GET /api/chat/history": { body: [{ role: "user", content: "hi", actions: null, created_at: "" }] },
    });
    await screen.findByTestId("chat-message-user");
    await user.click(screen.getByTestId("chat-toggle"));
    expect(screen.queryByTestId("chat-input")).not.toBeInTheDocument();
    await user.click(screen.getByTestId("chat-toggle"));
    expect(screen.getByTestId("chat-message-user")).toBeInTheDocument();
  });
});
