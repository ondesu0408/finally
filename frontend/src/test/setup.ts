import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { chartSeries, resetCharts } from "./charts";
import { FakeEventSource } from "./FakeEventSource";

/** jsdom has no canvas, so charts are replaced by recorders (see charts.ts). */
vi.mock("lightweight-charts", () => ({
  LineSeries: "Line",
  BaselineSeries: "Baseline",
  createChart: () => ({
    addSeries: () => chartSeries(),
    timeScale: () => ({ fitContent: vi.fn() }),
    remove: vi.fn(),
  }),
}));

Element.prototype.scrollIntoView = vi.fn();

beforeEach(() => {
  resetCharts();
  FakeEventSource.instances = [];
  vi.stubGlobal("EventSource", FakeEventSource);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
