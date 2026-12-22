"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { formatMoney, formatQuantity } from "@/lib/format";
import type { Prices, Side } from "@/lib/types";

interface Props {
  ticker: string;
  onTickerChange: (ticker: string) => void;
  prices: Prices;
  onTraded: () => Promise<void>;
}

/** Market orders at the current price. */
export function TradeBar({ ticker, onTickerChange, prices, onTraded }: Props) {
  const [quantity, setQuantity] = useState("");
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<{ ticker: string; ok: boolean; text: string } | null>(null);

  const amount = Number(quantity);
  const price = prices[ticker.trim()]?.price;

  async function trade(side: Side) {
    if (!(amount > 0)) {
      setResult({ ticker, ok: false, text: "Enter a quantity greater than 0" });
      return;
    }
    setPending(true);
    setResult(null);
    try {
      const { trade: fill } = await api.trade(ticker.trim(), side, amount);
      const verb = side === "buy" ? "Bought" : "Sold";
      setResult({
        ticker,
        ok: true,
        text: `${verb} ${formatQuantity(fill.quantity)} ${fill.ticker} at ${formatMoney(fill.price)}`,
      });
      await onTraded();
    } catch (cause) {
      setResult({ ticker, ok: false, text: (cause as Error).message });
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-label="Trade" className="flex min-h-12 flex-wrap items-center gap-2 bg-panel px-3 py-2">
      <input
        data-testid="trade-ticker"
        aria-label="Ticker"
        placeholder="Ticker"
        value={ticker}
        onFocus={(event) => {
          // Claim the field, so a late prefill cannot land while typing.
          onTickerChange(ticker);
          event.target.select();
        }}
        onChange={(event) => {
          onTickerChange(event.target.value.toUpperCase());
          setResult(null);
        }}
        className="field w-24 font-semibold"
      />
      <input
        data-testid="trade-quantity"
        aria-label="Quantity"
        placeholder="Quantity"
        type="number"
        min="0"
        step="any"
        value={quantity}
        onChange={(event) => {
          setQuantity(event.target.value);
          setResult(null);
        }}
        className="field w-24"
      />
      <button data-testid="trade-buy" className="submit" disabled={pending} onClick={() => trade("buy")}>
        Buy
      </button>
      <button
        data-testid="trade-sell"
        className="submit bg-transparent"
        disabled={pending}
        onClick={() => trade("sell")}
      >
        Sell
      </button>
      {result?.ticker === ticker ? (
        <p
          data-testid={result.ok ? "trade-result" : "trade-error"}
          role={result.ok ? "status" : "alert"}
          className={result.ok ? "text-up" : "text-down"}
        >
          {result.text}
        </p>
      ) : (
        price !== undefined && amount > 0 && <p className="text-muted">About {formatMoney(price * amount)}</p>
      )}
    </section>
  );
}
