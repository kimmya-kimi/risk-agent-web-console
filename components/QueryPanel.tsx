"use client";

import { useEffect, useMemo } from "react";
import { BarChart3, FileText, Play, Search, Stethoscope } from "lucide-react";
import {
  getDefaultRuleForProvince,
  getRuleOptionsForProvince,
  isRuleAllowedForProvince
} from "@/services/provinceRules";
import type { ConsoleMode, Province, QueryParams, RuleVersion, TimepointOption } from "@/types";

const provinces: Province[] = ["宁夏", "山东", "甘肃", "河北南网", "新疆"];
const modes: ConsoleMode[] = ["查询", "诊断", "自动探索", "回测"];
const timepoints: TimepointOption[] = [
  "全日",
  ...Array.from({ length: 24 }, (_, index) => `${String(index).padStart(2, "0")}:00` as const)
];

interface QueryPanelProps {
  params: QueryParams;
  loading: boolean;
  harnessLoading: boolean;
  reportLoading: boolean;
  showTimepointField?: boolean;
  showDiagnoseButton?: boolean;
  showReportButton?: boolean;
  onParamsChange: (params: QueryParams) => void;
  onQuery: () => void;
  onHarnessRun: () => void;
  onDiagnose: () => void;
  onGenerateReport: () => void;
}

export function QueryPanel({
  params,
  loading,
  harnessLoading,
  reportLoading,
  showTimepointField = true,
  showDiagnoseButton = true,
  showReportButton = true,
  onParamsChange,
  onQuery,
  onHarnessRun,
  onDiagnose,
  onGenerateReport
}: QueryPanelProps) {
  const ruleOptions = useMemo(() => getRuleOptionsForProvince(params.province), [params.province]);

  useEffect(() => {
    if (!isRuleAllowedForProvince(params.province, params.rule_version)) {
      onParamsChange({
        ...params,
        rule_version: getDefaultRuleForProvince(params.province)
      });
    }
  }, [onParamsChange, params]);

  const update = <K extends keyof QueryParams>(key: K, value: QueryParams[K]) => {
    onParamsChange({ ...params, [key]: value });
  };

  const updateProvince = (province: Province) => {
    onParamsChange({
      ...params,
      province,
      rule_version: getDefaultRuleForProvince(province)
    });
  };

  return (
    <section className="console-card rounded-lg p-4">
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
        <label className="space-y-1 text-sm text-slate-700">
          <span>省份</span>
          <select
            className="w-full rounded-md border border-line bg-white px-3 py-2 text-slate-950 outline-none focus:border-sky-400"
            value={params.province}
            onChange={(event) => updateProvince(event.target.value as Province)}
          >
            {provinces.map((province) => (
              <option key={province}>{province}</option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-sm text-slate-700">
          <span>日期</span>
          <input
            className="w-full rounded-md border border-line bg-white px-3 py-2 text-slate-950 outline-none focus:border-sky-400"
            type="date"
            value={params.target_date}
            onChange={(event) => update("target_date", event.target.value)}
          />
        </label>
        {showTimepointField ? (
          <label className="space-y-1 text-sm text-slate-700">
            <span>时点</span>
            <select
              className="w-full rounded-md border border-line bg-white px-3 py-2 text-slate-950 outline-none focus:border-sky-400"
              value={params.timepoint}
              onChange={(event) => update("timepoint", event.target.value as TimepointOption)}
            >
              {timepoints.map((timepoint) => (
                <option key={timepoint}>{timepoint}</option>
              ))}
            </select>
          </label>
        ) : null}
        <label className="space-y-1 text-sm text-slate-700 xl:col-span-1">
          <span>规则版本</span>
          <select
            className="w-full rounded-md border border-line bg-white px-3 py-2 text-slate-950 outline-none focus:border-sky-400"
            value={params.rule_version}
            onChange={(event) => update("rule_version", event.target.value as RuleVersion)}
          >
            {ruleOptions.map((rule) => (
              <option key={rule.rule_id} value={rule.label}>
                {rule.label}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-sm text-slate-700">
          <span>模式</span>
          <select
            className="w-full rounded-md border border-line bg-white px-3 py-2 text-slate-950 outline-none focus:border-sky-400"
            value={params.mode}
            onChange={(event) => update("mode", event.target.value as ConsoleMode)}
          >
            {modes.map((mode) => (
              <option key={mode}>{mode}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="mt-4 flex flex-wrap gap-3">
        <button
          className="inline-flex items-center gap-2 rounded-md bg-sky-600 px-4 py-2 text-sm font-medium text-white hover:bg-sky-500 disabled:cursor-not-allowed disabled:opacity-60"
          onClick={onQuery}
          disabled={loading}
        >
          <Search size={16} />
          {loading ? "查询中" : "查看推荐时点"}
        </button>
        <button
          className="inline-flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-4 py-2 text-sm font-medium text-emerald-700 hover:bg-emerald-100 disabled:cursor-not-allowed disabled:opacity-60"
          onClick={onHarnessRun}
          disabled={harnessLoading}
        >
          <Play size={16} />
          {harnessLoading ? "探索中" : "运行自动探索"}
        </button>
        {showDiagnoseButton ? (
          <button
            className="inline-flex items-center gap-2 rounded-md border border-amber-200 bg-amber-50 px-4 py-2 text-sm font-medium text-amber-700 hover:bg-amber-100"
            onClick={onDiagnose}
          >
            <Stethoscope size={16} />
            解释风险原因
          </button>
        ) : null}
        {showReportButton ? (
          <button
            className="inline-flex items-center gap-2 rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
            onClick={onGenerateReport}
            disabled={reportLoading}
          >
            <FileText size={16} />
            {reportLoading ? "生成中" : "生成风险报告"}
          </button>
        ) : null}
        <div className="ml-auto hidden items-center gap-2 rounded-md border border-line px-3 py-2 text-xs text-slate-500 lg:inline-flex">
          <BarChart3 size={15} />
          价差风险评估 · 历史表现校验
        </div>
      </div>
    </section>
  );
}
