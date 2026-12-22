import { formatMoney, formatPercent, formatQuantity, formatSignedMoney, trendOf, trendText } from "@/lib/format";
import type { Position } from "@/lib/types";
import { Panel } from "./Panel";

interface Props {
  positions: Position[];
  selected: string | null;
  onSelect: (ticker: string) => void;
}

const columns = ["Ticker", "Quantity", "Avg cost", "Price", "Unrealized P&L", "Change"];

export function PositionsTable({ positions, selected, onSelect }: Props) {
  return (
    <Panel title="Positions" data-testid="positions-table" className="min-h-40 lg:min-h-0">
      <div className="min-h-0 flex-1 overflow-auto">
        <table className="w-full text-right">
          <thead className="sticky top-0 bg-panel text-muted">
            <tr>
              {columns.map((column) => (
                <th key={column} className="px-3 pb-1 font-normal first:text-left">
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {positions.map((position) => {
              const { ticker } = position;
              const color = trendText[trendOf(position.unrealized_pnl)];
              return (
                <tr
                  key={ticker}
                  data-testid={`position-row-${ticker}`}
                  onClick={() => onSelect(ticker)}
                  className="h-7 cursor-pointer border-t border-line hover:bg-raised/60"
                >
                  <td className="px-3 text-left">
                    <button className={`font-semibold ${ticker === selected ? "text-accent" : ""}`}>{ticker}</button>
                  </td>
                  <td data-testid={`position-qty-${ticker}`} className="px-3">
                    {formatQuantity(position.quantity)}
                  </td>
                  <td className="px-3">{formatMoney(position.avg_cost)}</td>
                  <td className="px-3">{formatMoney(position.current_price)}</td>
                  <td className={`px-3 ${color}`}>{formatSignedMoney(position.unrealized_pnl)}</td>
                  <td className={`px-3 ${color}`}>{formatPercent(position.unrealized_pnl_pct)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {positions.length === 0 && <p className="px-3 py-3 text-muted">No open positions</p>}
      </div>
    </Panel>
  );
}
