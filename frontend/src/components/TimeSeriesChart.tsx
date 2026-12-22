"use client";

import {
  BaselineSeries,
  createChart,
  LineSeries,
  type ChartOptions,
  type DeepPartial,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef } from "react";
import { formatMoney } from "@/lib/format";
import type { Point } from "@/lib/series";

const UP = "#35c07a";
const DOWN = "#f4656c";

interface Props {
  points: Point[];
  color?: string;
  /** Draw green above and red below this value instead of using `color`. */
  baseline?: number;
  /** Line only: no axes, grid or crosshair. */
  sparkline?: boolean;
  attribution?: boolean;
}

const toData = ({ time, value }: Point) => ({ time: time as UTCTimestamp, value });
const localTime = (time: unknown) => new Date((time as number) * 1000).toLocaleTimeString("en-US", { hour12: false });

function chartOptions(sparkline: boolean, attribution: boolean): DeepPartial<ChartOptions> {
  const axis = { visible: !sparkline, borderColor: "#2b3646" };
  const grid = { visible: !sparkline, color: "#1c2532" };
  const crosshair = { visible: !sparkline, labelVisible: !sparkline, labelBackgroundColor: "#2b3646" };
  return {
    autoSize: true,
    handleScroll: false,
    handleScale: false,
    layout: {
      background: { color: "transparent" },
      textColor: "#8e9bad",
      fontFamily: "Archivo Variable, Arial, sans-serif",
      fontSize: 11,
      attributionLogo: attribution,
    },
    grid: { vertLines: grid, horzLines: grid },
    crosshair: { vertLine: crosshair, horzLine: crosshair },
    rightPriceScale: axis,
    timeScale: {
      ...axis,
      timeVisible: true,
      secondsVisible: true,
      minBarSpacing: 0.01,
      lockVisibleTimeRangeOnResize: true,
      tickMarkFormatter: localTime,
    },
    localization: { timeFormatter: localTime, priceFormatter: formatMoney },
  };
}

/** Line chart that always shows its whole series and grows as points arrive. */
export function TimeSeriesChart({ points, color = "#209dd7", baseline, sparkline = false, attribution = false }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi>(null);
  const series = useRef<ISeriesApi<"Line" | "Baseline">>(null);
  const drawn = useRef<Point[]>([]);

  useEffect(() => {
    const instance = createChart(container.current!, chartOptions(sparkline, attribution));
    const common = {
      lineWidth: sparkline ? 1 : 2,
      priceLineVisible: false,
      lastValueVisible: !sparkline,
      crosshairMarkerVisible: !sparkline,
    } as const;
    chart.current = instance;
    series.current =
      baseline === undefined
        ? instance.addSeries(LineSeries, common)
        : instance.addSeries(BaselineSeries, {
            ...common,
            baseValue: { type: "price", price: baseline },
            topLineColor: UP,
            bottomLineColor: DOWN,
          });
    drawn.current = [];
    return () => instance.remove();
  }, [sparkline, attribution, baseline]);

  useEffect(() => {
    if (baseline === undefined) series.current!.applyOptions({ color });
  }, [color, baseline]);

  useEffect(() => {
    const previous = drawn.current;
    const last = previous.at(-1);
    if (last && points[0]?.time === previous[0].time && points.at(-1)!.time >= last.time) {
      points.filter((point) => point.time >= last.time).forEach((point) => series.current!.update(toData(point)));
    } else {
      series.current!.setData(points.map(toData));
    }
    drawn.current = points;
    chart.current!.timeScale().fitContent();
  }, [points, sparkline, attribution, baseline]);

  return <div ref={container} className="absolute inset-0" />;
}
