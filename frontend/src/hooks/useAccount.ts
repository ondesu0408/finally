"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Portfolio, Snapshot, WatchlistItem } from "@/lib/types";

interface Account {
  portfolio: Portfolio | null;
  watchlist: WatchlistItem[];
  snapshots: Snapshot[];
}

/** The backend records a portfolio snapshot this often. */
const SNAPSHOT_INTERVAL_MS = 30_000;

/**
 * Portfolio, watchlist and value snapshots. Loaded on mount, whenever the price
 * stream (re)connects, with each new snapshot, and on `refresh()` after a change.
 */
export function useAccount(connected: boolean) {
  const [account, setAccount] = useState<Account>({ portfolio: null, watchlist: [], snapshots: [] });
  const [error, setError] = useState<string | null>(null);
  const latestRequest = useRef(0);

  const refresh = useCallback(() => {
    const request = ++latestRequest.current;
    const isLatest = () => request === latestRequest.current;
    return Promise.all([api.portfolio(), api.watchlist(), api.history()]).then(
      ([portfolio, watchlist, snapshots]) => {
        if (!isLatest()) return;
        setAccount({ portfolio, watchlist, snapshots });
        setError(null);
      },
      (cause: Error) => {
        if (isLatest()) setError(cause.message);
      },
    );
  }, []);

  useEffect(() => {
    void refresh();
    const timer = setInterval(refresh, SNAPSHOT_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [connected, refresh]);

  return { ...account, error, refresh };
}
