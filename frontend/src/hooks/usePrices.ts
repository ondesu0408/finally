"use client";

import { useEffect, useState } from "react";
import { extendHistory, type PriceHistory } from "@/lib/series";
import type { ConnectionStatus, Prices } from "@/lib/types";

/** Stream live prices, keeping the price history seen since page load. */
export function usePrices() {
  const [feed, setFeed] = useState<{ prices: Prices; history: PriceHistory }>({ prices: {}, history: {} });
  const [status, setStatus] = useState<ConnectionStatus>("reconnecting");

  useEffect(() => {
    const source = new EventSource("/api/stream/prices");
    source.onopen = () => setStatus("connected");
    source.onerror = () =>
      setStatus(source.readyState === EventSource.CLOSED ? "disconnected" : "reconnecting");
    source.onmessage = (event) => {
      const prices: Prices = JSON.parse(event.data);
      setFeed((previous) => ({ prices, history: extendHistory(previous.history, prices) }));
    };
    return () => source.close();
  }, []);

  return { ...feed, status };
}
