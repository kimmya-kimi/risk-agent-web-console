"use client";

import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";
import type { RiskDailyResponse } from "@/types";

interface ProbabilityChartProps {
  data: RiskDailyResponse;
}

const CHART_SYNC_ID = "risk-dashboard-sync";
const HOURS = Array.from({ length: 24 }, (_, hour) => `${String(hour).padStart(2, "0")}:00`);

const tooltipStyle = {
  background: "#ffffff",
  border: "1px solid #e5e7eb",
  borderRadius: 8,
  color: "#0f172a",
  boxShadow: "0 12px 32px rgba(15, 23, 42, 0.12)"
};

const cursorStyle = {
  stroke: "#94a3b8",
  strokeWidth: 1,
  strokeDasharray: "4 4"
};

function percentValue(value: number | null | undefined) {
  return value === null || value === undefined ? null : Number((value * 100).toFixed(0));
}

function tooltipFormatter(value: unknown) {
  if (value === null || value === undefined) {
    return ["--", ""];
  }
  return [`${value}`, ""];
}

function probabilityTooltipFormatter(value: unknown) {
  if (value === null || value === undefined) {
    return ["--", ""];
  }
  return [`${value}%`, ""];
}

export function ProbabilityChart({ data }: ProbabilityChartProps) {
  const itemBySlot = new Map(data.items.map((item) => [item.timepoint, item]));
  const chartData = HOURS.map((slot) => {
    const item = itemBySlot.get(slot);
    const positiveProb = percentValue(item?.prob_positive);
    const negativeProb = percentValue(item?.prob_negative);

    return {
      slot,
      正价差概率: positiveProb,
      负价差概率: negativeProb,
      中性概率:
        positiveProb === null || negativeProb === null
          ? null
          : Math.max(0, Number((100 - positiveProb - negativeProb).toFixed(0))),
      风险分: item?.risk_score ?? null
    };
  });

  return (
    <section className="console-card rounded-lg p-4">
      <div className="mb-4">
        <h2 className="text-lg font-semibold text-slate-950">方向概率图</h2>
        <p className="mt-1 text-sm text-slate-500">正价差、负价差与中性概率的日内走势</p>
      </div>
      <div className="h-[280px] rounded-lg border border-line bg-white p-2">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={chartData}
            margin={{ top: 10, right: 18, left: 0, bottom: 0 }}
            syncId={CHART_SYNC_ID}
            syncMethod="value"
          >
            <CartesianGrid stroke="#e5e7eb" vertical={false} />
            <XAxis dataKey="slot" tick={{ fill: "#64748b", fontSize: 12 }} interval={2} />
            <YAxis
              tick={{ fill: "#64748b", fontSize: 12 }}
              tickFormatter={(value) => `${value}%`}
              domain={[0, 100]}
            />
            <Tooltip
              cursor={cursorStyle}
              contentStyle={tooltipStyle}
              formatter={probabilityTooltipFormatter}
            />
            <Legend />
            <Line
              type="monotone"
              dataKey="正价差概率"
              stroke="#34d399"
              strokeWidth={2.5}
              dot={{ r: 2 }}
              activeDot={{ r: 5 }}
              connectNulls={false}
            />
            <Line
              type="monotone"
              dataKey="负价差概率"
              stroke="#fb7185"
              strokeWidth={2.5}
              dot={{ r: 2 }}
              activeDot={{ r: 5 }}
              connectNulls={false}
            />
            <Line
              type="monotone"
              dataKey="中性概率"
              stroke="#94a3b8"
              strokeWidth={2}
              dot={{ r: 2 }}
              activeDot={{ r: 5 }}
              connectNulls={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="mt-4">
        <h3 className="text-sm font-semibold text-slate-800">风险分走势</h3>
        <div className="mt-2 h-[220px] rounded-lg border border-line bg-white p-2">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={chartData}
              margin={{ top: 10, right: 18, left: 0, bottom: 0 }}
              syncId={CHART_SYNC_ID}
              syncMethod="value"
            >
              <CartesianGrid stroke="#e5e7eb" vertical={false} />
              <XAxis dataKey="slot" tick={{ fill: "#64748b", fontSize: 12 }} interval={2} />
              <YAxis tick={{ fill: "#64748b", fontSize: 12 }} domain={[0, 100]} />
              <Tooltip
                cursor={cursorStyle}
                contentStyle={tooltipStyle}
                formatter={tooltipFormatter}
              />
              <Line
                type="monotone"
                dataKey="风险分"
                stroke="#2563eb"
                strokeWidth={2.5}
                dot={{ r: 2 }}
                activeDot={{ r: 5 }}
                connectNulls={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
      <p className="mt-4 rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-slate-700">
        {data.daily_explanation}
      </p>
    </section>
  );
}
