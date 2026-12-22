import { formatMoney, formatPercent, trendOf } from "@/lib/format";
import { treemap } from "@/lib/treemap";
import type { Position } from "@/lib/types";
import { Panel } from "./Panel";

/** Layout space with roughly the panel's proportions; tiles are placed in percent of it. */
const AREA = { x: 0, y: 0, width: 200, height: 100 };
/** P&L percent at which a tile reaches full color. */
const FULL_COLOR_PCT = 5;

const hue = { profit: "#14804a", loss: "#b3323b", flat: "#2b3646" };

function tileColor({ unrealized_pnl, unrealized_pnl_pct }: Position) {
  const strength = 45 + 55 * Math.min(Math.abs(unrealized_pnl_pct) / FULL_COLOR_PCT, 1);
  return `color-mix(in srgb, ${hue[trendOf(unrealized_pnl)]} ${strength}%, #1c2532)`;
}

interface Props {
  positions: Position[];
  onSelect: (ticker: string) => void;
}

export function Heatmap({ positions, onSelect }: Props) {
  const sorted = [...positions].sort((a, b) => b.market_value - a.market_value);
  const total = positions.reduce((sum, position) => sum + position.market_value, 0);
  return (
    <Panel title="Portfolio heatmap" data-testid="heatmap" className="min-h-48 lg:min-h-0">
      {positions.length === 0 ? (
        <p data-testid="heatmap-empty" className="m-auto px-3 pb-6 text-center text-muted">
          Buy shares to see your holdings by weight
        </p>
      ) : (
        <div className="relative mx-3 mb-3 min-h-0 flex-1">
          {treemap(sorted, (position) => position.market_value, AREA).map(({ item, x, y, width, height }) => (
            <button
              key={item.ticker}
              data-testid={`heatmap-tile-${item.ticker}`}
              data-pnl={trendOf(item.unrealized_pnl)}
              title={`${item.ticker}: ${formatMoney(item.market_value)}, ${((item.market_value / total) * 100).toFixed(1)}% of holdings, ${formatPercent(item.unrealized_pnl_pct)}`}
              onClick={() => onSelect(item.ticker)}
              style={{
                left: `${(x / AREA.width) * 100}%`,
                top: `${(y / AREA.height) * 100}%`,
                width: `${(width / AREA.width) * 100}%`,
                height: `${(height / AREA.height) * 100}%`,
                backgroundColor: tileColor(item),
              }}
              className="absolute flex [container-type:size] flex-col items-center justify-center overflow-hidden border border-panel text-xs leading-tight text-white"
            >
              <span className="hidden font-bold [@container(min-width:36px)_and_(min-height:16px)]:block">{item.ticker}</span>
              <span className="hidden [@container(min-width:48px)_and_(min-height:32px)]:block">{formatPercent(item.unrealized_pnl_pct)}</span>
            </button>
          ))}
        </div>
      )}
    </Panel>
  );
}
