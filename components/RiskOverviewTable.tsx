"use client";

import { useMemo, useState } from "react";
import type { ActiveRuleMode, RiskTimepoint } from "@/types";

const levelClass: Record<string, string> = {
  强正向: "bg-emerald-50 text-emerald-700 border-emerald-200",
  弱正向: "bg-lime-50 text-lime-700 border-lime-200",
  中性: "bg-slate-100 text-slate-600 border-slate-200",
  弱负向: "bg-amber-50 text-amber-700 border-amber-200",
  强负向: "bg-rose-50 text-rose-700 border-rose-200"
};

const riskClass: Record<string, string> = {
  低: "bg-emerald-50 text-emerald-700 border-emerald-200",
  中: "bg-orange-50 text-orange-700 border-orange-200",
  高: "bg-red-50 text-red-700 border-red-200",
  极高: "bg-rose-100 text-rose-800 border-rose-200"
};

interface RiskOverviewTableProps {
  items: RiskTimepoint[];
  selectedTimepoint: string;
  activeRule: string;
  activeRuleMode: ActiveRuleMode;
  activeRuleSource: "manual" | "harness";
  activeRuleReason?: string;
  onSelect: (item: RiskTimepoint) => void;
}

function percent(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `${Math.round(value * 100)}%`;
}

function neutralPercent(item: RiskTimepoint | null) {
  if (!item || item.prob_positive === null || item.prob_negative === null || item.prob_positive === undefined || item.prob_negative === undefined) {
    return "--";
  }
  return `${Math.max(0, Math.round((1 - item.prob_positive - item.prob_negative) * 100))}%`;
}

function allHours() {
  return Array.from({ length: 24 }, (_, index) => `${String(index).padStart(2, "0")}:00`);
}

type DisplayRow = {
  timepoint: string;
  item: RiskTimepoint | null;
};

export function RiskOverviewTable({
  items,
  selectedTimepoint,
  activeRule,
  activeRuleMode,
  activeRuleSource,
  activeRuleReason,
  onSelect
}: RiskOverviewTableProps) {
  const [filter, setFilter] = useState<"all" | "high" | "missing">("all");
  const rows = useMemo<DisplayRow[]>(() => {
    const byTimepoint = new Map(items.map((item) => [item.timepoint, item]));
    return allHours().map((timepoint) => ({ timepoint, item: byTimepoint.get(timepoint) ?? null }));
  }, [items]);
  const filteredRows = rows.filter((row) => {
    if (filter === "high") {
      return Number(row.item?.risk_score ?? 0) >= 70;
    }
    if (filter === "missing") {
      return !row.item;
    }
    return true;
  });

  return (
    <section className="console-card rounded-lg p-4">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-950">24点方向概率总览</h2>
          <p className="mt-1 text-sm text-slate-500">完整展示 24 个时点，点击任一时点查看解释与样本诊断</p>
        </div>
        <div className="flex items-center gap-2">
          {[
            ["all", "全部"],
            ["high", "高风险"],
            ["missing", "数据不足"]
          ].map(([key, label]) => (
            <button
              key={key}
              className={`rounded-full border px-3 py-1 text-xs ${
                filter === key ? "border-sky-200 bg-sky-50 text-sky-700" : "border-line bg-white text-slate-500"
              }`}
              onClick={() => setFilter(key as "all" | "high" | "missing")}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <div className="mb-4 rounded-md border border-line bg-slate-50 px-3 py-2 text-sm text-slate-700">
        {activeRuleMode === "per_timepoint_best"
          ? "当前主图使用分时点自动探索最优规则组合，24 个时点分别采用推荐规则。"
          : activeRuleSource === "harness"
            ? `当前主图使用自动探索推荐规则：${activeRule}`
            : `当前主图使用手动选择规则：${activeRule}`}
        {activeRuleReason && (
          <div className="mt-1 text-xs leading-5 text-slate-500">推荐原因：{activeRuleReason}</div>
        )}
      </div>
      <div className="table-scrollbar max-h-[520px] overflow-auto">
        <table className="min-w-[1160px] w-full border-separate border-spacing-0 text-sm">
          <thead className="sticky top-0 z-10 bg-slate-50 text-left text-xs text-slate-500">
            <tr>
              <th className="border-b border-line px-3 py-3">时点</th>
              <th className="border-b border-line px-3 py-3">方向判断</th>
              <th className="border-b border-line px-3 py-3">正价差概率</th>
              <th className="border-b border-line px-3 py-3">负价差概率</th>
              <th className="border-b border-line px-3 py-3">中性概率</th>
              <th className="border-b border-line px-3 py-3">风险分</th>
              <th className="border-b border-line px-3 py-3">风险等级</th>
              <th className="border-b border-line px-3 py-3">可信度</th>
              <th className="border-b border-line px-3 py-3">推荐动作</th>
              <th className="border-b border-line px-3 py-3">原因标签</th>
            </tr>
          </thead>
          <tbody>
            {filteredRows.length === 0 && (
              <tr>
                <td className="border-b border-line px-3 py-6 text-center text-slate-500" colSpan={10}>
                  当前筛选条件下没有可展示时点
                </td>
              </tr>
            )}
            {filteredRows.map(({ timepoint, item }) => {
              if (!item) {
                return (
                  <tr key={timepoint} className="bg-white">
                    <td className="border-b border-line px-3 py-3 font-medium text-slate-950">{timepoint}</td>
                    <td className="border-b border-line px-3 py-3 text-slate-400">数据不足</td>
                    <td className="border-b border-line px-3 py-3 text-slate-400">--</td>
                    <td className="border-b border-line px-3 py-3 text-slate-400">--</td>
                    <td className="border-b border-line px-3 py-3 text-slate-400">--</td>
                    <td className="border-b border-line px-3 py-3 text-slate-400">--</td>
                    <td className="border-b border-line px-3 py-3">
                      <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-500">--</span>
                    </td>
                    <td className="border-b border-line px-3 py-3 text-slate-400">--</td>
                    <td className="border-b border-line px-3 py-3 text-slate-400">数据不足</td>
                    <td className="border-b border-line px-3 py-3 text-slate-400">--</td>
                  </tr>
                );
              }
              const weak = item.sample_count < 20 || item.confidence === "低";
              const active = selectedTimepoint === item.timepoint;
              return (
                <tr
                  key={item.timepoint}
                  className={`cursor-pointer transition hover:bg-sky-50 ${
                    active ? "bg-sky-50" : "bg-white"
                  }`}
                  onClick={() => onSelect(item)}
                >
                  <td className="border-b border-line px-3 py-3 font-medium text-slate-950">{item.timepoint}</td>
                  <td className="border-b border-line px-3 py-3">
                    <span className={`rounded-full border px-2.5 py-1 text-xs ${levelClass[item.direction_level]}`}>
                      {item.direction_level}
                    </span>
                  </td>
                  <td className="border-b border-line px-3 py-3 text-emerald-700">{percent(item.prob_positive)}</td>
                  <td className="border-b border-line px-3 py-3 text-rose-700">{percent(item.prob_negative)}</td>
                  <td className="border-b border-line px-3 py-3 text-slate-600">{neutralPercent(item)}</td>
                  <td className="border-b border-line px-3 py-3 font-semibold text-slate-950">{item.risk_score ?? "--"}</td>
                  <td className="border-b border-line px-3 py-3">
                    <span className={`rounded-full border px-2.5 py-1 text-xs ${riskClass[item.risk_level || ""] || riskClass.低}`}>
                      {item.risk_level || "--"}
                    </span>
                  </td>
                  <td className="border-b border-line px-3 py-3">
                    <span className={item.confidence === "低" ? "text-amber-700" : "text-slate-700"}>
                      {item.confidence}
                    </span>
                    {weak && <span className="ml-2 rounded bg-amber-50 px-2 py-0.5 text-xs text-amber-700">样本不足</span>}
                  </td>
                  <td className="border-b border-line px-3 py-3 text-slate-700">{item.recommendation || item.action_suggestion}</td>
                  <td className="border-b border-line px-3 py-3">
                    <div className="flex flex-wrap gap-1">
                      {(item.reason_tags?.length ? item.reason_tags : ["--"]).map((tag) => (
                        <span key={tag} className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs text-slate-600">
                          {tag}
                        </span>
                      ))}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
