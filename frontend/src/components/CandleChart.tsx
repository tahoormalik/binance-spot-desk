import { useEffect, useRef } from "react";
import { createChart, type IChartApi } from "lightweight-charts";
import type { Candle } from "../api";

export function CandleChart({ candles }: { candles: Candle[] }) {
  const host = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = host.current;
    if (!node) return;
    const chart: IChartApi = createChart(node, {
      height: 320,
      layout: { background: { color: "#11141b" }, textColor: "#d6d3d1" },
      grid: { vertLines: { color: "#1f2430" }, horzLines: { color: "#1f2430" } },
      rightPriceScale: { borderColor: "#1f2430" },
      timeScale: { borderColor: "#1f2430" },
    });
    const series = chart.addCandlestickSeries({
      upColor: "#34d399",
      downColor: "#fb7185",
      wickUpColor: "#34d399",
      wickDownColor: "#fb7185",
      borderVisible: false,
    });
    series.setData(
      candles.map((candle) => ({
        time: Math.floor(candle.open_time / 1000) as never,
        open: candle.open,
        high: candle.high,
        low: candle.low,
        close: candle.close,
      })),
    );
    chart.timeScale().fitContent();
    const observer = new ResizeObserver(() => chart.applyOptions({ width: node.clientWidth }));
    observer.observe(node);
    return () => {
      observer.disconnect();
      chart.remove();
    };
  }, [candles]);

  return <div ref={host} className="w-full" />;
}
