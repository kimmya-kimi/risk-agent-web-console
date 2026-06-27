"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";
import type { RiskDailyResponse, RiskTimepoint } from "@/types";

interface ProbabilityChartProps {
  data: RiskDailyResponse;
  selectedTimepoint?: string;
}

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

function spreadValue(value: number | null | undefined) {
  return value === null || value === undefined ? "--" : value.toFixed(2);
}

function findDistributionItem(items: RiskTimepoint[], selectedTimepoint?: string) {
  const selected = selectedTimepoint
    ? items.find((item) => item.timepoint === selectedTimepoint)
    : undefined;
  if (selected?.spread_distribution?.bins?.length) {
    return selected;
  }
  return items.find((item) => item.spread_distribution?.bins?.length);
}

export function ProbabilityChart({ data, selectedTimepoint }: ProbabilityChartProps) {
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
    };
  });
  const distributionItem = findDistributionItem(data.items, selectedTimepoint);
  const spreadDistribution = distributionItem?.spread_distribution;
  const distributionData =
    spreadDistribution?.bins.map((bin) => ({
      ...bin,
      区间: `${bin.bin_start.toFixed(0)} ~ ${bin.bin_end.toFixed(0)}`,
      频数: bin.frequency,
    })) ?? [];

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
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-800">
              双尾价差样本分布图（日前 - 实时）
            </h3>
            <p className="mt-1 text-xs text-slate-500">
              {spreadDistribution?.bins.length
                ? `${distributionItem?.timepoint ?? "--"} 相似样本 ${
                    spreadDistribution.sample_count
                  } 条；负数表示实时价高于日前，正数表示日前价高于实时。`
                : "当前结果未返回价差样本分布，待样本分布字段接入后展示。"}
            </p>
          </div>
          {spreadDistribution?.bins.length ? (
            <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-slate-500 md:grid-cols-4">
              <span>左侧VaR {spreadValue(spreadDistribution.left_var_95)}</span>
              <span>左侧CVaR {spreadValue(spreadDistribution.left_cvar_95)}</span>
              <span>右侧VaR {spreadValue(spreadDistribution.right_var_95)}</span>
              <span>右侧CVaR {spreadValue(spreadDistribution.right_cvar_95)}</span>
            </div>
          ) : null}
        </div>
        <div className="mt-2 h-[220px] rounded-lg border border-line bg-white p-2">
          {distributionData.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={distributionData} margin={{ top: 10, right: 18, left: 0, bottom: 0 }}>
                <CartesianGrid stroke="#e5e7eb" vertical={false} />
                <XAxis
                  dataKey="bin_mid"
                  type="number"
                  tick={{ fill: "#64748b", fontSize: 12 }}
                  tickFormatter={(value) => `${Number(value).toFixed(0)}`}
                  domain={["dataMin", "dataMax"]}
                />
                <YAxis tick={{ fill: "#64748b", fontSize: 12 }} allowDecimals={false} />
                <Tooltip
                  cursor={{ fill: "rgba(148, 163, 184, 0.12)" }}
                  contentStyle={tooltipStyle}
                  formatter={tooltipFormatter}
                  labelFormatter={(_, payload) => {
                    const row = payload?.[0]?.payload;
                    return row ? `价差区间：${row.区间}` : "";
                  }}
                />
                <ReferenceLine
                  x={0}
                  stroke="#111827"
                  strokeDasharray="4 4"
                  ifOverflow="extendDomain"
                  label={{ value: "价差=0", position: "top", fill: "#111827", fontSize: 12 }}
                />
                {spreadDistribution?.left_var_95 !== null &&
                spreadDistribution?.left_var_95 !== undefined ? (
                  <ReferenceLine
                    x={spreadDistribution.left_var_95}
                    stroke="#f59e0b"
                    strokeWidth={2}
                    ifOverflow="extendDomain"
                    label={{ value: "左侧VaR", position: "insideTop", fill: "#b45309", fontSize: 11 }}
                  />
                ) : null}
                {spreadDistribution?.left_cvar_95 !== null &&
                spreadDistribution?.left_cvar_95 !== undefined ? (
                  <ReferenceLine
                    x={spreadDistribution.left_cvar_95}
                    stroke="#ef4444"
                    strokeWidth={2}
                    ifOverflow="extendDomain"
                    label={{ value: "左侧CVaR", position: "insideTop", fill: "#b91c1c", fontSize: 11 }}
                  />
                ) : null}
                {spreadDistribution?.right_var_95 !== null &&
                spreadDistribution?.right_var_95 !== undefined ? (
                  <ReferenceLine
                    x={spreadDistribution.right_var_95}
                    stroke="#38bdf8"
                    strokeWidth={2}
                    ifOverflow="extendDomain"
                    label={{ value: "右侧VaR", position: "insideTop", fill: "#0284c7", fontSize: 11 }}
                  />
                ) : null}
                {spreadDistribution?.right_cvar_95 !== null &&
                spreadDistribution?.right_cvar_95 !== undefined ? (
                  <ReferenceLine
                    x={spreadDistribution.right_cvar_95}
                    stroke="#1d4ed8"
                    strokeWidth={2}
                    ifOverflow="extendDomain"
                    label={{ value: "右侧CVaR", position: "insideTop", fill: "#1d4ed8", fontSize: 11 }}
                  />
                ) : null}
                <Bar dataKey="频数" stroke="#334155" strokeWidth={1} radius={[3, 3, 0, 0]}>
                  {distributionData.map((row) => (
                    <Cell
                      key={`${row.bin_start}-${row.bin_end}`}
                      fill={row.bin_mid < 0 ? "#fed7aa" : "#bfdbfe"}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <div className="flex h-full items-center justify-center rounded-md bg-slate-50 text-sm text-slate-500">
              当前时点暂无可展示的价差样本分布
            </div>
          )}
        </div>
      </div>
      <p className="mt-4 rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-slate-700">
        {data.daily_explanation}
      </p>
    </section>
  );
}
