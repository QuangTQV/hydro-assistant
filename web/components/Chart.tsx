"use client";

import * as echarts from "echarts";
import { useEffect, useRef } from "react";

type Series = { name: string; data: number[]; type?: "line" | "bar" };

export function Chart({ labels, series }: { labels: string[]; series: Series[] }) {
  const element = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!element.current) return;
    const dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    const chart = echarts.init(element.current, dark ? "dark" : undefined);
    chart.setOption({
      backgroundColor: "transparent",
      tooltip: { trigger: "axis" },
      legend: { top: 0 },
      grid: { left: 48, right: 16, top: 32, bottom: 32 },
      xAxis: { type: "category", data: labels },
      yAxis: { type: "value" },
      series: series.map((s) => ({ name: s.name, type: s.type ?? "line", data: s.data })),
    });
    const resize = () => chart.resize();
    window.addEventListener("resize", resize);
    return () => {
      window.removeEventListener("resize", resize);
      chart.dispose();
    };
  }, [labels, series]);

  return <div ref={element} className="chart" />;
}
