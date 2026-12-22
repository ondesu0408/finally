import { vi } from "vitest";

type SeriesMock = Record<"applyOptions" | "setData" | "update", ReturnType<typeof vi.fn>>;

/** Every chart series created during the current test, in creation order. */
export const createdSeries: SeriesMock[] = [];

export function chartSeries(): SeriesMock {
  const series = { applyOptions: vi.fn(), setData: vi.fn(), update: vi.fn() };
  createdSeries.push(series);
  return series;
}

export const resetCharts = () => createdSeries.splice(0);
