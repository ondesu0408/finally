import { formatMoney, formatSignedMoney, trendOf, trendText } from "@/lib/format";
import type { ConnectionStatus, Portfolio } from "@/lib/types";

const statusView: Record<ConnectionStatus, { label: string; dot: string }> = {
  connected: { label: "Live", dot: "bg-up" },
  reconnecting: { label: "Connecting", dot: "bg-accent" },
  disconnected: { label: "Disconnected, reload the page", dot: "bg-down" },
};

function Figure({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline gap-2">
      <dt className="text-muted">{label}</dt>
      <dd className="text-base font-semibold">{children}</dd>
    </div>
  );
}

interface Props {
  portfolio: Portfolio | null;
  status: ConnectionStatus;
  error: string | null;
}

export function Header({ portfolio, status, error }: Props) {
  const { label, dot } = statusView[status];
  const pnl = portfolio?.unrealized_pnl ?? 0;
  return (
    <header className="flex min-h-12 flex-wrap items-center gap-x-6 gap-y-1 bg-panel px-3 py-1">
      <h1 className="text-lg font-bold [font-stretch:115%]">
        Fin<span className="text-accent">Ally</span>
      </h1>
      <dl className="flex flex-wrap gap-x-6">
        <Figure label="Total value">
          <span data-testid="total-value">{portfolio ? formatMoney(portfolio.total_value) : "--"}</span>
        </Figure>
        <Figure label="Cash">
          <span data-testid="cash-balance">{portfolio ? formatMoney(portfolio.cash_balance) : "--"}</span>
        </Figure>
        <Figure label="Unrealized P&L">
          <span className={trendText[trendOf(pnl)]}>{portfolio ? formatSignedMoney(pnl) : "--"}</span>
        </Figure>
      </dl>
      {error && (
        <p role="alert" className="min-w-0 truncate text-down">
          Could not load your account: {error}
        </p>
      )}
      <div
        data-testid="connection-status"
        data-status={status}
        role="status"
        className="ml-auto flex items-center gap-2 text-muted"
      >
        <span className={`size-2 rounded-full ${dot}`} />
        {label}
      </div>
    </header>
  );
}
