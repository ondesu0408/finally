import type { Prices, Snapshot } from "./types";

/** A chart point; `time` is whole Unix seconds. */
export interface Point {
  time: number;
  value: number;
}

export type PriceHistory = Record<string, Point[]>;

export const MAX_POINTS = 2000;
const TRIM_TO = 1500;

/**
 * Append a point, keeping times strictly ascending: a point in the same second
 * as the last one (or earlier) replaces its value. Trims in chunks so the first
 * point changes rarely.
 */
export function appendPoint(points: Point[], time: number, value: number): Point[] {
  const second = Math.floor(time);
  const last = points.at(-1);
  if (last && second <= last.time) {
    return last.value === value ? points : [...points.slice(0, -1), { time: last.time, value }];
  }
  const kept = points.length >= MAX_POINTS ? points.slice(-TRIM_TO) : points;
  return [...kept, { time: second, value }];
}

/** Add one SSE event to the history; tickers missing from the event are dropped. */
export function extendHistory(history: PriceHistory, prices: Prices): PriceHistory {
  return Object.fromEntries(
    Object.values(prices).map(({ ticker, timestamp, price }) => [
      ticker,
      appendPoint(history[ticker] ?? [], timestamp, price),
    ]),
  );
}

/** Portfolio snapshots as chart points; the last snapshot in a second wins. */
export function snapshotPoints(snapshots: Snapshot[]): Point[] {
  const bySecond = new Map<number, number>();
  for (const { recorded_at, total_value } of snapshots) {
    bySecond.set(Math.floor(Date.parse(recorded_at) / 1000), total_value);
  }
  return [...bySecond].map(([time, value]) => ({ time, value })).sort((a, b) => a.time - b.time);
}
