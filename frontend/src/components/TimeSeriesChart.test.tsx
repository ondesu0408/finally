import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { createdSeries } from "@/test/charts";
import { TimeSeriesChart } from "./TimeSeriesChart";

const a = { time: 1, value: 10 };
const b = { time: 2, value: 11 };
const c = { time: 3, value: 12 };

it("loads the series once, then appends only new points", () => {
  const { rerender } = render(<TimeSeriesChart points={[a, b]} />);
  const [series] = createdSeries;
  expect(series.setData).toHaveBeenCalledExactlyOnceWith([a, b]);

  rerender(<TimeSeriesChart points={[a, b, c]} />);
  expect(series.setData).toHaveBeenCalledTimes(1);
  expect(series.update.mock.calls.map(([point]) => point)).toEqual([b, c]);
});

it("reloads when old points were trimmed", () => {
  const { rerender } = render(<TimeSeriesChart points={[a, b]} />);
  rerender(<TimeSeriesChart points={[b, c]} />);
  expect(createdSeries[0].setData).toHaveBeenLastCalledWith([b, c]);
});
