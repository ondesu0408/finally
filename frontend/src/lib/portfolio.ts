import type { Portfolio, Position, Prices } from "./types";

function valuePosition(position: Position, prices: Prices): Position {
  const { ticker, quantity, avg_cost } = position;
  const current_price = prices[ticker]?.price ?? position.current_price;
  return {
    ...position,
    current_price,
    market_value: quantity * current_price,
    unrealized_pnl: quantity * (current_price - avg_cost),
    unrealized_pnl_pct: ((current_price - avg_cost) / avg_cost) * 100,
  };
}

/** Revalue a fetched portfolio at the latest streamed prices. */
export function valuePortfolio(portfolio: Portfolio, prices: Prices): Portfolio {
  const positions = portfolio.positions.map((position) => valuePosition(position, prices));
  const sum = (key: "market_value" | "unrealized_pnl") =>
    positions.reduce((total, position) => total + position[key], 0);
  return {
    cash_balance: portfolio.cash_balance,
    total_value: portfolio.cash_balance + sum("market_value"),
    unrealized_pnl: sum("unrealized_pnl"),
    positions,
  };
}
