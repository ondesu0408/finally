import { describe, expect, it } from "vitest";
import { aaplPortfolio, tick } from "@/test/fixtures";
import { formatPercent, formatSignedMoney, trendOf } from "./format";
import { valuePortfolio } from "./portfolio";
import { appendPoint, extendHistory, MAX_POINTS, snapshotPoints, type Point } from "./series";
import { treemap } from "./treemap";

describe("valuePortfolio", () => {
  it("revalues positions at streamed prices", () => {
    const live = valuePortfolio(aaplPortfolio, { AAPL: tick("AAPL", 192.24) });
    expect(live.positions[0].market_value).toBeCloseTo(1922.4);
    expect(live.positions[0].unrealized_pnl_pct).toBeCloseTo(0.913, 3);
    expect(live.unrealized_pnl).toBeCloseTo(17.4);
    expect(live.total_value).toBeCloseTo(10_017.4);
  });

  it("keeps the fetched price when the stream has none", () => {
    expect(valuePortfolio(aaplPortfolio, {}).total_value).toBeCloseTo(10_000);
  });
});

describe("price history", () => {
  it("keeps one point per second, latest value winning", () => {
    let points: Point[] = [];
    points = appendPoint(points, 100.1, 1);
    points = appendPoint(points, 100.6, 2);
    points = appendPoint(points, 101.1, 3);
    points = appendPoint(points, 99, 4);
    expect(points).toEqual([
      { time: 100, value: 2 },
      { time: 101, value: 4 },
    ]);
  });

  it("is bounded", () => {
    let points: Point[] = [];
    for (let second = 0; second < MAX_POINTS * 2; second += 1) points = appendPoint(points, second, second);
    expect(points.length).toBeLessThanOrEqual(MAX_POINTS);
    expect(points.at(-1)!.time).toBe(MAX_POINTS * 2 - 1);
  });

  it("drops tickers missing from the event", () => {
    const history = extendHistory({}, { AAPL: tick("AAPL", 1), V: tick("V", 2) });
    expect(Object.keys(extendHistory(history, { V: tick("V", 3) }))).toEqual(["V"]);
  });
});

it("snapshotPoints merges snapshots recorded in the same second", () => {
  expect(
    snapshotPoints([
      { total_value: 1, recorded_at: "2026-12-11T10:00:00.100000Z" },
      { total_value: 2, recorded_at: "2026-12-11T10:00:00.900000Z" },
      { total_value: 3, recorded_at: "2026-12-11T10:00:01.000000Z" },
    ]).map(({ value }) => value),
  ).toEqual([2, 3]);
});

it("treemap tiles are proportional to weight and fill the area", () => {
  const weights = [50, 25, 15, 10];
  const tiles = treemap(weights, (weight) => weight, { x: 0, y: 0, width: 200, height: 100 });
  tiles.forEach(({ item, width, height }) => expect(width * height).toBeCloseTo(item * 200));
});

it("formats signs, and treats values that round to zero as flat", () => {
  expect(formatSignedMoney(17.4)).toBe("+$17.40");
  expect(formatSignedMoney(-3)).toBe("-$3.00");
  expect(formatPercent(-0.001)).toBe("0.00%");
  expect(trendOf(-0.001)).toBe("flat");
});
