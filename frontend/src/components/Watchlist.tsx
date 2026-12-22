"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { formatPercent, trendOf, trendText } from "@/lib/format";
import type { Point, PriceHistory } from "@/lib/series";
import type { Prices, PriceUpdate, WatchlistItem } from "@/lib/types";
import { FlashPrice } from "./FlashPrice";
import { Panel } from "./Panel";
import { TimeSeriesChart } from "./TimeSeriesChart";

const SPARKLINE_POINTS = 120;
const sparklineColor = { profit: "#35c07a", loss: "#f4656c", flat: "#8e9bad" };

interface RowProps {
  item: WatchlistItem;
  update?: PriceUpdate;
  points: Point[];
  selected: boolean;
  onSelect: () => void;
  onRemove: () => void;
}

function WatchlistRow({ item, update, points, selected, onSelect, onRemove }: RowProps) {
  const { ticker } = item;
  const change = update?.session_change_percent ?? item.session_change_percent;
  const trend = trendOf(change ?? 0);
  return (
    <tr
      data-testid={`watchlist-row-${ticker}`}
      onClick={onSelect}
      className={`group h-9 cursor-pointer border-t border-line ${selected ? "bg-raised" : "hover:bg-raised/60"}`}
    >
      <td className={`border-l-3 pl-2 ${selected ? "border-accent" : "border-transparent"}`}>
        <button aria-pressed={selected} className={`font-semibold ${selected ? "text-accent" : ""}`}>
          {ticker}
        </button>
      </td>
      <td className="relative h-9 w-16">
        <TimeSeriesChart points={points.slice(-SPARKLINE_POINTS)} color={sparklineColor[trend]} sparkline />
      </td>
      <td data-testid={`watchlist-price-${ticker}`} className="text-right">
        <FlashPrice update={update} fallback={item.price} />
      </td>
      <td data-testid={`watchlist-change-${ticker}`} className={`pl-1 text-right ${trendText[trend]}`}>
        {change == null ? "--" : formatPercent(change)}
      </td>
      <td className="w-7 text-center">
        <button
          data-testid={`watchlist-remove-${ticker}`}
          aria-label={`Remove ${ticker} from watchlist`}
          title={`Remove ${ticker}`}
          onClick={(event) => {
            event.stopPropagation();
            onRemove();
          }}
          className="size-6 text-muted hover:text-down"
        >
          &times;
        </button>
      </td>
    </tr>
  );
}

interface Props {
  items: WatchlistItem[];
  prices: Prices;
  history: PriceHistory;
  selected: string | null;
  onSelect: (ticker: string) => void;
  onChanged: () => Promise<void>;
}

const NO_POINTS: Point[] = [];

export function Watchlist({ items, prices, history, selected, onSelect, onChanged }: Props) {
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function change(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      await onChanged();
      return true;
    } catch (cause) {
      setError((cause as Error).message);
      return false;
    }
  }

  async function add(event: React.FormEvent) {
    event.preventDefault();
    const ticker = draft.trim();
    if (ticker && (await change(() => api.addTicker(ticker)))) setDraft("");
  }

  return (
    <Panel title="Watchlist" data-testid="watchlist">
      <form onSubmit={add} className="flex gap-2 px-3 pb-2">
        <input
          data-testid="watchlist-add-input"
          aria-label="Ticker to add"
          placeholder="Add ticker"
          value={draft}
          onChange={(event) => {
            setDraft(event.target.value.toUpperCase());
            setError(null);
          }}
          className="field min-w-0 flex-1"
        />
        <button data-testid="watchlist-add-button" className="submit">
          Add
        </button>
      </form>
      {error && (
        <p data-testid="watchlist-error" role="alert" className="px-3 pb-2 text-down">
          {error}
        </p>
      )}
      <div className="min-h-0 flex-1 overflow-y-auto">
        <table className="w-full">
          <thead className="sr-only">
            <tr>
              <th>Ticker</th>
              <th>Trend</th>
              <th>Price</th>
              <th>Change since session open</th>
              <th>Remove</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <WatchlistRow
                key={item.ticker}
                item={item}
                update={prices[item.ticker]}
                points={history[item.ticker] ?? NO_POINTS}
                selected={item.ticker === selected}
                onSelect={() => onSelect(item.ticker)}
                onRemove={() => change(() => api.removeTicker(item.ticker))}
              />
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
