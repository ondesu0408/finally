"use client";

import { useState } from "react";
import { useAccount } from "@/hooks/useAccount";
import { usePrices } from "@/hooks/usePrices";
import { valuePortfolio } from "@/lib/portfolio";
import type { Point } from "@/lib/series";
import { ChatPanel } from "./ChatPanel";
import { Header } from "./Header";
import { Heatmap } from "./Heatmap";
import { MainChart } from "./MainChart";
import { PnlChart } from "./PnlChart";
import { PositionsTable } from "./PositionsTable";
import { TradeBar } from "./TradeBar";
import { Watchlist } from "./Watchlist";

const NO_POINTS: Point[] = [];

export function Terminal() {
  const { prices, history, status } = usePrices();
  const { portfolio: stored, watchlist, snapshots, error, refresh } = useAccount(status === "connected");
  const [chosen, setChosen] = useState<string | null>(null);
  const [typedTicker, setTypedTicker] = useState<string | null>(null);
  const [chatOpen, setChatOpen] = useState(true);

  const portfolio = stored && valuePortfolio(stored, prices);
  const positions = portfolio?.positions ?? [];
  const available = [...watchlist, ...positions].map(({ ticker }) => ticker);
  const selected = chosen && available.includes(chosen) ? chosen : (available[0] ?? null);

  /** Choosing a ticker replaces whatever was typed in the trade bar. */
  function select(ticker: string) {
    setChosen(ticker);
    setTypedTicker(null);
  }

  return (
    <div className="grid gap-px bg-line lg:h-dvh lg:grid-rows-[auto_minmax(0,1fr)]">
      <Header portfolio={portfolio} status={status} error={error} />
      <main
        className={`grid min-h-0 gap-px ${
          chatOpen
            ? "lg:grid-cols-[264px_minmax(0,1fr)_264px] xl:grid-cols-[300px_minmax(0,1fr)_340px]"
            : "lg:grid-cols-[264px_minmax(0,1fr)_36px] xl:grid-cols-[300px_minmax(0,1fr)_36px]"
        }`}
      >
        <Watchlist
          items={watchlist}
          prices={prices}
          history={history}
          selected={selected}
          onSelect={select}
          onChanged={refresh}
        />
        <div className="grid min-h-0 min-w-0 gap-px lg:grid-rows-[minmax(220px,1.7fr)_auto_minmax(150px,1fr)_minmax(120px,0.9fr)] lg:overflow-y-auto">
          <MainChart
            ticker={selected}
            update={selected ? prices[selected] : undefined}
            points={(selected && history[selected]) || NO_POINTS}
          />
          <TradeBar
            ticker={typedTicker ?? selected ?? ""}
            onTickerChange={setTypedTicker}
            prices={prices}
            onTraded={refresh}
          />
          <div className="grid min-h-0 gap-px sm:grid-cols-2">
            <Heatmap positions={positions} onSelect={select} />
            <PnlChart snapshots={snapshots} />
          </div>
          <PositionsTable positions={positions} selected={selected} onSelect={select} />
        </div>
        <ChatPanel open={chatOpen} onToggle={() => setChatOpen(!chatOpen)} onReply={refresh} />
      </main>
    </div>
  );
}
