import { useMemo } from "react";
import { snapshotPoints } from "@/lib/series";
import type { Snapshot } from "@/lib/types";
import { Panel } from "./Panel";
import { TimeSeriesChart } from "./TimeSeriesChart";

/** Every account starts with this much cash, so it splits profit from loss. */
const STARTING_VALUE = 10_000;

export function PnlChart({ snapshots }: { snapshots: Snapshot[] }) {
  const points = useMemo(() => snapshotPoints(snapshots), [snapshots]);
  return (
    <Panel
      title="Portfolio value"
      data-testid="pnl-chart"
      data-points={snapshots.length}
      className="min-h-48 lg:min-h-0"
    >
      <div className="relative min-h-0 flex-1">
        <TimeSeriesChart points={points} baseline={STARTING_VALUE} />
        {points.length === 0 && (
          <p className="absolute inset-0 grid place-items-center text-muted">
            The first value is recorded within 30 seconds
          </p>
        )}
      </div>
    </Panel>
  );
}
