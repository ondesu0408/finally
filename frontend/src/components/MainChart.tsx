import { formatPercent, trendOf, trendText } from "@/lib/format";
import type { Point } from "@/lib/series";
import type { PriceUpdate } from "@/lib/types";
import { FlashPrice } from "./FlashPrice";
import { TimeSeriesChart } from "./TimeSeriesChart";

interface Props {
  ticker: string | null;
  update?: PriceUpdate;
  points: Point[];
}

/** Quote and price chart for the selected ticker, from prices seen since page load. */
export function MainChart({ ticker, update, points }: Props) {
  const change = update?.session_change_percent;
  return (
    <section
      aria-label="Price chart"
      data-testid="main-chart"
      data-ticker={ticker ?? ""}
      className="flex min-h-72 min-w-0 flex-col bg-panel lg:min-h-0"
    >
      {ticker ? (
        <>
          <div className="flex items-baseline gap-3 px-3 pt-2 [font-stretch:112%]">
            <h2 className="text-2xl font-bold text-accent">{ticker}</h2>
            <span className="text-2xl font-semibold">
              <FlashPrice update={update} />
            </span>
            {change !== undefined && (
              <span className={`text-sm font-semibold ${trendText[trendOf(change)]}`}>{formatPercent(change)}</span>
            )}
          </div>
          <div className="relative min-h-0 flex-1">
            <TimeSeriesChart key={ticker} points={points} attribution />
            {points.length === 0 && (
              <p className="absolute inset-0 grid place-items-center text-muted">Waiting for a price</p>
            )}
          </div>
        </>
      ) : (
        <p className="m-auto text-muted">Add a ticker to the watchlist to see its chart</p>
      )}
    </section>
  );
}
