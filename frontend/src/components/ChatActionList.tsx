import { formatMoney, formatQuantity } from "@/lib/format";
import type { ChatActions, TradeAction, WatchlistAction } from "@/lib/types";

function describeTrade({ side, quantity, ticker, status, price, error }: TradeAction) {
  const order = `${formatQuantity(quantity)} ${ticker}`;
  if (status === "error") return `Could not ${side} ${order}: ${error}`;
  return `${side === "buy" ? "Bought" : "Sold"} ${order} at ${formatMoney(price!)}`;
}

function describeWatchlistChange({ action, ticker, status, error }: WatchlistAction) {
  if (status === "error") return `Could not ${action} ${ticker}: ${error}`;
  return action === "add" ? `Added ${ticker} to watchlist` : `Removed ${ticker} from watchlist`;
}

/** Results of the actions the assistant ran, in execution order. */
export function ChatActionList({ actions }: { actions: ChatActions }) {
  const results = [
    ...actions.watchlist_changes.map((change) => ({ status: change.status, text: describeWatchlistChange(change) })),
    ...actions.trades.map((trade) => ({ status: trade.status, text: describeTrade(trade) })),
  ];
  if (results.length === 0) return null;
  return (
    <ul className="mt-2 space-y-1">
      {results.map(({ status, text }, index) => (
        <li
          key={index}
          data-testid="chat-action"
          data-status={status}
          className={`border-l-2 pl-2 ${status === "ok" ? "border-up text-up" : "border-down text-down"}`}
        >
          {text}
        </li>
      ))}
    </ul>
  );
}
