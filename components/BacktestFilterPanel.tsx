"use client";

import { Download, RotateCw } from "lucide-react";
import {
  getDefaultRuleForProvince,
  getRuleOptionsForProvince
} from "@/services/provinceRules";
import type { Province, QueryParams, RuleVersion } from "@/types";

const provinces: Province[] = ["宁夏", "山东", "甘肃", "河北南网", "新疆"];

interface BacktestFilterPanelProps {
  params: QueryParams;
  startDate: string;
  endDate: string;
  loading: boolean;
  onParamsChange: (params: QueryParams) => void;
  onStartDateChange: (value: string) => void;
  onEndDateChange: (value: string) => void;
  onRunBacktest: () => void;
  onExportBacktest: () => void;
}

export function BacktestFilterPanel({
  params,
  startDate,
  endDate,
  loading,
  onParamsChange,
  onStartDateChange,
  onEndDateChange,
  onRunBacktest,
  onExportBacktest
}: BacktestFilterPanelProps) {
  const ruleOptions = getRuleOptionsForProvince(params.province);

  const updateProvince = (province: Province) => {
    onParamsChange({
      ...params,
      province,
      rule_version: getDefaultRuleForProvince(province)
    });
  };

  return (
    <section className="console-card rounded-lg p-4">
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <label className="space-y-1 text-sm text-slate-600">
          <span>省份</span>
          <select
            className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-slate-900 outline-none focus:border-sky-400"
            value={params.province}
            onChange={(event) => updateProvince(event.target.value as Province)}
          >
            {provinces.map((province) => (
              <option key={province}>{province}</option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-sm text-slate-600">
          <span>开始日期</span>
          <input
            className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-slate-900 outline-none focus:border-sky-400"
            type="date"
            value={startDate}
            onChange={(event) => onStartDateChange(event.target.value)}
          />
        </label>
        <label className="space-y-1 text-sm text-slate-600">
          <span>结束日期</span>
          <input
            className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-slate-900 outline-none focus:border-sky-400"
            type="date"
            value={endDate}
            onChange={(event) => onEndDateChange(event.target.value)}
          />
        </label>
        <label className="space-y-1 text-sm text-slate-600">
          <span>策略 / 规则来源</span>
          <select
            className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-slate-900 outline-none focus:border-sky-400"
            value={params.rule_version}
            onChange={(event) =>
              onParamsChange({
                ...params,
                rule_version: event.target.value as RuleVersion
              })
            }
          >
            {ruleOptions.map((rule) => (
              <option key={rule.rule_id} value={rule.label}>
                {rule.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="mt-4 flex flex-wrap gap-3">
        <button
          className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
          onClick={onRunBacktest}
          disabled={loading}
        >
          <RotateCw size={16} />
          {loading ? "正在读取预测记录与真实结果" : "运行收益回测"}
        </button>
        <button
          className="inline-flex items-center gap-2 rounded-md border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          onClick={onExportBacktest}
        >
          <Download size={16} />
          导出回测结果
        </button>
      </div>
    </section>
  );
}
