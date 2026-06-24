"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { agentLogsMock } from "@/mock/agentLogs";
import { harnessResultsMock } from "@/mock/harnessResults";
import { riskDailyMock } from "@/mock/riskDaily";
import {
  generateReportPdf,
  loadAgentLogs,
  loadAttributionHypotheses,
  loadDiagnostics,
  loadEvidenceContext,
  loadHarness,
  loadRecentBacktestSummary,
  loadRisk,
  runAttributionHypothesis,
  runProfitEvaluation
} from "@/services/riskDataService";
import type {
  AgentLog,
  ActiveRuleMode,
  AttributionHypothesis,
  AttributionRunResponse,
  EvidenceContextResponse,
  HarnessResultResponse,
  ProfitBacktestSummary as ProfitBacktestSummaryData,
  QueryParams,
  DailyRiskSummary,
  RiskDailyResponse,
  RiskTimepoint,
  TopRiskSlot
} from "@/types";
import { AgentTimeline } from "./AgentTimeline";
import { AppNavigation } from "./AppNavigation";
import { AttributionEvidencePanel } from "./AttributionEvidencePanel";
import { AttributionHypothesisPanel } from "./AttributionHypothesisPanel";
import { BacktestFilterPanel } from "./BacktestFilterPanel";
import { DiagnosticsPanel } from "./DiagnosticsPanel";
import { FengXiaoxianWidget } from "./FengXiaoxianWidget";
import { HarnessComparison } from "./HarnessComparison";
import { Header } from "./Header";
import { MarketEventsPanel } from "./MarketEventsPanel";
import { ProbabilityChart } from "./ProbabilityChart";
import { ProfitBacktestSummary } from "./ProfitBacktestSummary";
import { QueryPanel } from "./QueryPanel";
import { RiskOverviewTable } from "./RiskOverviewTable";
import { TimepointDetailCard } from "./TimepointDetailCard";

export type ConsolePage =
  | "dashboard"
  | "risk-query"
  | "harness"
  | "backtest"
  | "attribution"
  | "market-events"
  | "reports";

function today() {
  const current = new Date();
  const offset = current.getTimezoneOffset();
  return new Date(current.getTime() - offset * 60_000).toISOString().slice(0, 10);
}

function dateDaysAgo(days: number) {
  const current = new Date();
  current.setDate(current.getDate() - days);
  const offset = current.getTimezoneOffset();
  return new Date(current.getTime() - offset * 60_000).toISOString().slice(0, 10);
}

function percent(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "-";
  }
  return `${Math.round(value * 100)}%`;
}

function numberText(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "-";
  }
  return Number(value).toFixed(2);
}

function DashboardRiskSummary({
  activeRule,
  activeRuleMode,
  activeRuleSource,
  activeRuleReason,
  profitBacktest
}: {
  activeRule: string;
  activeRuleMode: ActiveRuleMode;
  activeRuleSource: "manual" | "harness";
  activeRuleReason: string;
  profitBacktest: ProfitBacktestSummaryData;
}) {
  const isPerTimepointBest = activeRuleMode === "per_timepoint_best";
  return (
    <section className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(320px,0.85fr)]">
      <div className="console-card rounded-lg p-4">
        <p className="text-xs text-slate-400">当前最优规则</p>
        <h2 className="mt-2 text-lg font-semibold text-slate-950">
          {isPerTimepointBest ? "分时点自动探索最优规则组合" : activeRule}
        </h2>
        <p className="mt-2 text-sm leading-6 text-slate-400">
          来源：{isPerTimepointBest ? "分时点自动探索" : activeRuleSource === "harness" ? "自动探索推荐" : "手动选择"}
        </p>
        {activeRuleReason ? (
          <p className="mt-3 rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-sm leading-6 text-sky-800">
            推荐原因：{activeRuleReason}
          </p>
        ) : (
          <p className="mt-3 text-sm leading-6 text-slate-400">
            运行自动探索后，推荐规则会反哺主图；手动切换规则后以用户选择为准。
          </p>
        )}
      </div>
      <div className="console-card rounded-lg p-4">
        <p className="text-xs text-slate-400">收益回测摘要</p>
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
          <div>
            <dt className="text-slate-500">交易次数</dt>
            <dd className="mt-1 font-semibold text-slate-950">{profitBacktest.trade_count}</dd>
          </div>
          <div>
            <dt className="text-slate-500">累计方向收益</dt>
            <dd className="mt-1 font-semibold text-slate-950">{numberText(profitBacktest.total_pnl)}</dd>
          </div>
          <div>
            <dt className="text-slate-500">最大亏损</dt>
            <dd className="mt-1 font-semibold text-slate-950">{numberText(profitBacktest.max_loss)}</dd>
          </div>
          <div>
            <dt className="text-slate-500">单次平均收益</dt>
            <dd className="mt-1 font-semibold text-slate-950">{numberText(profitBacktest.avg_pnl_per_trade)}</dd>
          </div>
        </dl>
        <p className="mt-3 text-xs leading-5 text-slate-500">
          当前收益用于评估方向判断的历史表现，不代表最终交易结算结果。
        </p>
      </div>
      <div className="console-card rounded-lg p-4 xl:col-span-2">
        <p className="text-xs text-slate-400">今日主要风险提示</p>
        <p className="mt-2 text-sm leading-6 text-slate-600">
          首页聚焦主图、最优规则和收益摘要。需要查看单时点解释时，可点击 24 点方向概率总览中的对应时点。
        </p>
      </div>
    </section>
  );
}

function dash(value: string | number | null | undefined) {
  if (value === null || value === undefined || value === "") {
    return "--";
  }
  return String(value);
}

function metricNumber(value: number | null | undefined, unit = "") {
  if (value === null || value === undefined) {
    return "--";
  }
  return `${Number(value).toLocaleString("zh-CN", { maximumFractionDigits: 2 })}${unit}`;
}

function riskLevelClass(level: string | null | undefined) {
  const styles: Record<string, string> = {
    低: "border-emerald-200 bg-emerald-50 text-emerald-700",
    中: "border-sky-200 bg-sky-50 text-sky-700",
    高: "border-amber-200 bg-amber-50 text-amber-700",
    极高: "border-rose-200 bg-rose-50 text-rose-700"
  };
  return styles[level || ""] || "border-slate-200 bg-slate-50 text-slate-600";
}

function ReasonTags({ tags }: { tags?: string[] }) {
  if (!tags?.length) {
    return <span className="text-slate-500">--</span>;
  }
  return (
    <div className="flex flex-wrap gap-1.5">
      {tags.map((tag) => (
        <span key={tag} className="rounded-full border border-sky-200 bg-sky-50 px-2 py-0.5 text-xs text-sky-700">
          {tag}
        </span>
      ))}
    </div>
  );
}

function DashboardRiskBoard({ data }: { data: RiskDailyResponse }) {
  const overall = data.overall;
  const dataQuality = data.data_quality;
  const dataStatusValue =
    dataQuality?.status === "error"
      ? "来源异常"
      : dataQuality?.status === "warning"
        ? "需复核"
        : overall?.data_status || "完整";
  const dataStatusSub =
    dataQuality?.mismatches?.[0] ||
    dataQuality?.warnings?.[0] ||
    (overall?.missing_fields?.length ? `待补充：${overall.missing_fields.join("、")}` : "当前主要字段可用");
  const cards = [
    {
      label: "今日综合风险分",
      value: overall?.risk_score === null || overall?.risk_score === undefined ? "--" : String(overall.risk_score),
      sub: `风险等级：${overall?.risk_level || "--"}`
    },
    {
      label: "高风险时段数",
      value: String(overall?.high_risk_slots_count ?? "--"),
      sub: "风险等级达到高或极高"
    },
    {
      label: "建议重点关注时段",
      value: overall?.recommended_slots?.length ? overall.recommended_slots.slice(0, 4).join("、") : "--",
      sub: overall?.recommended_slots?.length ? `共 ${overall.recommended_slots.length} 个重点时段` : "待补充"
    },
    {
      label: "整体可信度",
      value: overall?.overall_confidence || "--",
      sub: "结合样本数与时点可信度"
    },
    {
      label: "数据状态",
      value: dataStatusValue,
      sub: dataStatusSub
    }
  ];

  return (
    <section className="space-y-4">
      <div>
        <p className="text-xs font-semibold text-sky-700">价差风险评估</p>
        <h2 className="mt-1 text-xl font-semibold text-slate-950">风险量化看板</h2>
      </div>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
        {cards.map((card) => (
          <div key={card.label} className="console-card rounded-lg p-4">
            <p className="text-xs text-slate-400">{card.label}</p>
            <p className="mt-2 text-2xl font-semibold text-slate-950">{card.value}</p>
            <p className="mt-2 text-xs leading-5 text-slate-400">{card.sub}</p>
          </div>
        ))}
      </div>
      <section className="console-card rounded-lg p-5">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
          <div>
            <h2 className="text-lg font-semibold text-slate-950">今日核心结论</h2>
            <p className="mt-3 max-w-5xl text-sm leading-7 text-slate-700">
              {data.daily_explanation || "当前尚未形成完整核心结论，请先运行价差风险评估。"}
            </p>
          </div>
          <span className={`shrink-0 rounded-full border px-3 py-1 text-xs font-semibold ${riskLevelClass(overall?.risk_level)}`}>
            {overall?.risk_level ? `风险等级：${overall.risk_level}` : "风险等级：--"}
          </span>
        </div>
      </section>
    </section>
  );
}

function TopRiskSlotsTable({ slots }: { slots?: TopRiskSlot[] }) {
  return (
    <section className="console-card rounded-lg p-4">
      <div className="mb-4">
        <h2 className="text-lg font-semibold text-white">高风险时段详情 Top 10</h2>
        <p className="mt-1 text-sm text-slate-400">按风险分降序展示重点时段及主要边界条件</p>
      </div>
      <div className="table-scrollbar overflow-auto">
        <table className="min-w-[1500px] w-full border-separate border-spacing-0 text-sm">
          <thead className="bg-slate-950/95 text-left text-xs text-slate-400">
            <tr>
              {["日期", "时段", "风险分", "风险等级", "方向判断", "正价差概率", "负价差概率", "电价", "竞价空间", "新能源预测出力", "新能源实际/最新出力", "新能源偏差", "负荷预测/实际", "负荷偏差", "回测方向命中率", "样本数", "原因标签"].map((header) => (
                <th key={header} className="border-b border-line px-3 py-3">{header}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {!slots?.length && (
              <tr>
                <td className="border-b border-line px-3 py-6 text-center text-slate-400" colSpan={17}>
                  当前没有可展示的高风险时段
                </td>
              </tr>
            )}
            {slots?.map((slot) => (
              <tr key={`${slot.date}-${slot.timepoint}`} className="hover:bg-cyan-400/8">
                <td className="border-b border-line px-3 py-3 text-slate-300">{dash(slot.date)}</td>
                <td className="border-b border-line px-3 py-3 font-medium text-white">{dash(slot.timepoint)}</td>
                <td className="border-b border-line px-3 py-3 font-semibold text-white">{dash(slot.risk_score)}</td>
                <td className="border-b border-line px-3 py-3">
                  <span className={`rounded-full border px-2.5 py-1 text-xs ${riskLevelClass(slot.risk_level)}`}>
                    {dash(slot.risk_level)}
                  </span>
                </td>
                <td className="border-b border-line px-3 py-3 text-slate-200">{dash(slot.direction)}</td>
                <td className="border-b border-line px-3 py-3 text-emerald-200">{percent(slot.prob_positive)}</td>
                <td className="border-b border-line px-3 py-3 text-rose-200">{percent(slot.prob_negative)}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{metricNumber(slot.price)}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{metricNumber(slot.bidding_space, " MW")}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{metricNumber(slot.renewable_forecast, " MW")}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{metricNumber(slot.renewable_actual, " MW")}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{metricNumber(slot.renewable_deviation, " MW")}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">
                  {slot.load_forecast === null || slot.load_forecast === undefined ? "--" : `${metricNumber(slot.load_forecast, " MW")} / ${metricNumber(slot.load_actual, " MW")}`}
                </td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{metricNumber(slot.load_deviation, " MW")}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{percent(slot.backtest_direction_accuracy)}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{dash(slot.sample_count)}</td>
                <td className="border-b border-line px-3 py-3"><ReasonTags tags={slot.reason_tags} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function DailyRiskSummaryTable({ rows }: { rows?: DailyRiskSummary[] }) {
  return (
    <section className="console-card rounded-lg p-4">
      <div className="mb-4">
        <h2 className="text-lg font-semibold text-white">近14日风险运行汇总</h2>
        <p className="mt-1 text-sm text-slate-400">按日期跟踪风险分、高风险时段和历史校验状态</p>
      </div>
      <div className="table-scrollbar overflow-auto">
        <table className="min-w-[980px] w-full border-separate border-spacing-0 text-sm">
          <thead className="bg-slate-950/95 text-left text-xs text-slate-400">
            <tr>
              {["日期", "平均风险分", "最高风险分", "高风险时段数", "建议关注时段数", "方向命中率", "强信号命中率", "方向收益/避损", "数据状态", "运行状态"].map((header) => (
                <th key={header} className="border-b border-line px-3 py-3">{header}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {!rows?.length && (
              <tr>
                <td className="border-b border-line px-3 py-6 text-center text-slate-400" colSpan={10}>
                  运行记录待积累
                </td>
              </tr>
            )}
            {rows?.map((row) => (
              <tr key={row.date} className="hover:bg-cyan-400/8">
                <td className="border-b border-line px-3 py-3 text-white">{row.date}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{dash(row.average_risk_score)}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{dash(row.max_risk_score)}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{dash(row.high_risk_slots_count)}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{dash(row.recommended_slots_count)}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{row.direction_accuracy === null || row.direction_accuracy === undefined ? "待验证" : percent(row.direction_accuracy)}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{row.strong_signal_accuracy === null || row.strong_signal_accuracy === undefined ? "待验证" : percent(row.strong_signal_accuracy)}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{metricNumber(row.direction_pnl)}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{row.data_status || "待验证"}</td>
                <td className="border-b border-line px-3 py-3 text-slate-300">{row.run_status || "待验证"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function HarnessSummaryCard({ data, loading }: { data: HarnessResultResponse; loading: boolean }) {
  const timepointRules = data.timepoint_best_rules?.length ? data.timepoint_best_rules : data.timepoint_recommendations ?? [];
  const tradeableCount = timepointRules.filter((item) => item.is_tradeable).length;

  return (
    <section className="console-card rounded-lg p-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <p className="text-xs text-slate-500">当前推荐最优规则</p>
          <h2 className="mt-2 text-2xl font-semibold text-slate-950">{data.recommended_rule_id || data.recommended_rule || "-"}</h2>
          <p className="mt-3 max-w-4xl text-sm leading-6 text-slate-600">{data.recommended_reason || data.reason || "尚未运行自动探索。"}</p>
        </div>
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">
          <div>运行状态：{loading ? "运行中" : data.status || "待运行"}</div>
          <div className="mt-2">可交易时点：{tradeableCount} / {timepointRules.length || 24}</div>
        </div>
      </div>
    </section>
  );
}

function ReportsCenter({
  params,
  selected,
  reportLoading,
  onGenerateReport
}: {
  params: QueryParams;
  selected: RiskTimepoint | null;
  reportLoading: boolean;
  onGenerateReport: () => void;
}) {
  return (
    <section className="console-card rounded-lg p-5">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <h2 className="text-xl font-semibold text-slate-950">报告中心</h2>
          <p className="mt-2 text-sm leading-6 text-slate-600">
            生成当前查询条件下的 PDF 风险日报。报告口径沿用后端报告服务，不在前端重新计算概率、样本筛选或收益。
          </p>
          <div className="mt-4 grid gap-2 text-sm text-slate-600">
            <div>省份：{params.province}</div>
            <div>日期：{params.target_date}</div>
            <div>时点：{selected?.timepoint || params.timepoint}</div>
            <div>规则：{params.rule_version}</div>
          </div>
        </div>
        <button
          className="rounded-md bg-slate-900 px-5 py-3 text-sm font-semibold text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
          onClick={onGenerateReport}
          disabled={reportLoading}
        >
          {reportLoading ? "生成中" : "生成 PDF 日报"}
        </button>
      </div>
      <div className="mt-5 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-500">
        最近报告列表暂未持久化。当前版本生成后由浏览器直接下载 PDF，后续可接入报告归档接口。
      </div>
    </section>
  );
}

function buildPerTimepointRuleMap(data: HarnessResultResponse) {
  const recommendations = data.timepoint_best_rules?.length
    ? data.timepoint_best_rules
    : data.timepoint_recommendations ?? [];

  return recommendations.reduce<Record<string, string>>((acc, item) => {
    const timepoint = item.timepoint;
    const rule = item.recommended_rule_id;
    if (timepoint && rule) {
      acc[timepoint] = rule;
    }
    return acc;
  }, {});
}

function hasPerTimepointRuleMap(map: Record<string, string>) {
  return Object.keys(map).length > 0;
}

function isAutoDynamicRule(rule: string) {
  return ["自动择优", "auto", "mixed", "per_timepoint_best", "auto_dynamic_selection", "分时点自动探索最优规则组合"].includes(
    String(rule || "").trim()
  );
}

function backtestTargetLabel(rule: string) {
  return isAutoDynamicRule(rule) ? "自动探索动态择优策略" : `指定规则：${rule}`;
}

function buildEmptyRiskDaily(province: QueryParams["province"], targetDate: string, message: string): RiskDailyResponse {
  return {
    request_id: `empty-${Date.now()}`,
    province,
    target_date: targetDate,
    rule_version: "自动择优",
    selected_rule_version: "自动择优",
    items: [],
    daily_explanation: message,
    summary: {
      positive_slots_count: 0,
      negative_slots_count: 0,
      neutral_slots_count: 0,
      low_confidence_slots_count: 24,
      recommended_slots: [],
      caution_slots: [],
      observe_slots: []
    },
    overall: {
      risk_score: null,
      risk_level: "--",
      high_risk_slots_count: 0,
      recommended_slots: [],
      overall_confidence: "待补充",
      data_status: "待补充",
      missing_fields: ["风险结果"]
    },
    data_quality: {
      status: "error",
      selected_province: province,
      report_province: province,
      weather_source_province: "-",
      bidding_space_source_province: "-",
      renewable_source_province: "-",
      load_source_province: "-",
      slot_count: 0,
      missing_slots: [],
      warnings: [message],
      mismatches: []
    },
    top_risk_slots: [],
    daily_summary_14d: []
  };
}

export function ConsoleShell({ page = "dashboard" }: { page?: ConsolePage }) {
  const [params, setParams] = useState<QueryParams>({
    province: "宁夏",
    target_date: today(),
    timepoint: "全日",
    rule_version: "自动择优",
    mode: "查询"
  });
  const [riskDaily, setRiskDaily] = useState<RiskDailyResponse>(() => ({
    ...riskDailyMock,
    target_date: today(),
    items: riskDailyMock.items.map((item) => ({ ...item, target_date: today() }))
  }));
  const [selected, setSelected] = useState<RiskTimepoint | null>(() => ({
    ...riskDailyMock.items[14],
    target_date: today()
  }));
  const [harness, setHarness] = useState<HarnessResultResponse>(harnessResultsMock);
  const [profitBacktest, setProfitBacktest] = useState<ProfitBacktestSummaryData>({
    province: "宁夏",
    rule_version: "自动择优",
    window: "",
    record_count: 0,
    evaluated_count: 0,
    trade_count: 0,
    correct_count: 0,
    wrong_count: 0,
    win_rate: null,
    direction_accuracy: null,
    total_pnl: null,
    avg_pnl_per_trade: null,
    max_gain: null,
    max_loss: null,
    profit_factor: null,
    insufficient_sample_rate: null,
    strong_signal_accuracy: null,
    status: "no_prediction_records",
    source: "frontend_empty",
    message: "暂无已验证的预测记录。"
  });
  const [attributionHypotheses, setAttributionHypotheses] = useState<AttributionHypothesis[]>([]);
  const [attributionRun, setAttributionRun] = useState<AttributionRunResponse | null>(null);
  const [attributionEvidence, setAttributionEvidence] = useState<EvidenceContextResponse>({
    province: "宁夏",
    start_date: dateDaysAgo(30),
    end_date: today(),
    rules: [],
    news: [],
    data_validation: []
  });
  const [logs, setLogs] = useState<AgentLog[]>(agentLogsMock);
  const [activeRule, setActiveRule] = useState(params.rule_version);
  const [activeRuleMode, setActiveRuleMode] = useState<ActiveRuleMode>("global_rule");
  const [perTimepointRuleMap, setPerTimepointRuleMap] = useState<Record<string, string>>({});
  const [activeRuleSource, setActiveRuleSource] = useState<"manual" | "harness">("manual");
  const [activeRuleReason, setActiveRuleReason] = useState("");
  const [loading, setLoading] = useState(false);
  const [diagnosticsLoading, setDiagnosticsLoading] = useState(false);
  const [harnessLoading, setHarnessLoading] = useState(false);
  const [attributionLoading, setAttributionLoading] = useState(false);
  const [reportLoading, setReportLoading] = useState(false);
  const [backtestLoading, setBacktestLoading] = useState(false);
  const [backtestStartDate, setBacktestStartDate] = useState(() => dateDaysAgo(90));
  const [backtestEndDate, setBacktestEndDate] = useState(() => today());
  const [fallbackWarning, setFallbackWarning] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const [diagnosticsHighlighted, setDiagnosticsHighlighted] = useState(false);
  const diagnosticsTimer = useRef<number | null>(null);

  const visibleItems = useMemo(() => {
    if (params.timepoint === "全日") {
      return riskDaily.items;
    }
    return riskDaily.items.filter((item) => item.timepoint === params.timepoint);
  }, [params.timepoint, riskDaily.items]);

  const applyFallbackState = (error?: string) => {
    if (error) {
      setFallbackWarning("当前接口不可用，已切换为模拟数据");
      setErrorMessage(error);
    }
  };

  const handleParamsChange = useCallback((nextParams: QueryParams) => {
    setParams((current) => {
      const ruleChanged = nextParams.rule_version !== current.rule_version;
      const provinceChanged = nextParams.province !== current.province;
      if (ruleChanged || provinceChanged) {
        setActiveRule(nextParams.rule_version);
        setActiveRuleMode("global_rule");
        setPerTimepointRuleMap({});
        setActiveRuleSource("manual");
        setActiveRuleReason("");
      }
      return nextParams;
    });
  }, []);

  const applyRiskResult = (
    riskResult: RiskDailyResponse,
    requestedTimepoint: string,
    preferredTimepoint?: string,
    expectedProvince = params.province
  ) => {
    if (riskResult.province && riskResult.province !== expectedProvince) {
      const message = `当前返回省份与选择省份不一致：选择 ${expectedProvince}，返回 ${riskResult.province}。请重新查询或检查数据源配置。`;
      setRiskDaily(buildEmptyRiskDaily(expectedProvince, params.target_date, message));
      setSelected(null);
      setFallbackWarning("当前结果省份不一致，已停止展示该结果");
      setErrorMessage(message);
      return;
    }
    setRiskDaily(riskResult);
    const nextSelected =
      requestedTimepoint === "全日"
        ? riskResult.items.find((item) => item.timepoint === preferredTimepoint) ?? riskResult.items[0]
        : riskResult.items.find((item) => item.timepoint === requestedTimepoint) ?? riskResult.items[0];
    setSelected(nextSelected ?? null);
  };

  useEffect(() => {
    let cancelled = false;

    async function loadInitialData() {
      setLoading(true);
      const [riskResult, profitResult, attributionResult, evidenceResult] = await Promise.all([
        loadRisk({ ...params, active_rule: activeRule, active_rule_source: activeRuleSource }),
        loadRecentBacktestSummary(params.province, isAutoDynamicRule(activeRule) ? "per_timepoint_best" : activeRule),
        loadAttributionHypotheses(),
        loadEvidenceContext({
          province: params.province,
          start_date: dateDaysAgo(30),
          end_date: today(),
          factors: "renewable,bidding_space,weather,tie_line,load,thermal,spread_momentum"
        })
      ]);

      if (cancelled) {
        return;
      }

      applyRiskResult(riskResult.data, params.timepoint, undefined, params.province);
      setProfitBacktest(profitResult.data);
      setAttributionHypotheses(attributionResult.data);
      setAttributionEvidence(evidenceResult.data);
      applyFallbackState(
        riskResult.error || profitResult.error || attributionResult.error || evidenceResult.error
      );
      setLoading(false);
    }

    loadInitialData().catch((error) => {
      if (!cancelled) {
        setFallbackWarning("当前接口不可用，已切换为模拟数据");
        setErrorMessage(error instanceof Error ? error.message : "初始数据加载失败");
        setLoading(false);
      }
    });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleQuery = async () => {
    setLoading(true);
    const usePerTimepointBest = activeRuleMode === "per_timepoint_best" && hasPerTimepointRuleMap(perTimepointRuleMap);
    const backtestRule = usePerTimepointBest || isAutoDynamicRule(activeRule) ? "per_timepoint_best" : activeRule;
    const queryParams = usePerTimepointBest
      ? {
          ...params,
          rule_version: "自动择优",
          rule_mode: "per_timepoint_best" as const,
          per_timepoint_rules: perTimepointRuleMap,
          active_rule: "per_timepoint_best",
          active_rule_source: "harness" as const
        }
      : {
          ...params,
          rule_version: activeRule,
          rule_mode: "global_rule" as const,
          active_rule: activeRule,
          active_rule_source: activeRuleSource
        };
    const [riskResult, profitResult] = await Promise.all([
      loadRisk(queryParams),
      loadRecentBacktestSummary(params.province, backtestRule)
    ]);

    applyRiskResult(riskResult.data, params.timepoint, selected?.timepoint, params.province);
    setProfitBacktest(profitResult.data);
    setLogs((current) => [
      {
        id: `query-${Date.now()}`,
        timestamp: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
        actor: "网页控制台",
        message: `刷新风险查询：${params.province} ${params.target_date} ${params.timepoint}，生效规则 ${
          usePerTimepointBest ? "分时点自动探索最优规则组合" : activeRule
        }`,
        status: "done"
      },
      ...current
    ]);
    applyFallbackState(riskResult.error || profitResult.error);
    setLoading(false);
  };

  const handleHarnessRun = async () => {
    setHarnessLoading(true);
    setLogs((current) => [
      {
        id: `harness-running-${Date.now()}`,
        timestamp: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
        actor: "自动探索",
        message: "运行自动探索任务，调用候选生成、规则运行、评估打分与规则选择流程",
        status: "running"
      },
      ...current
    ]);
    const result = await loadHarness(params);
    setHarness(result.data);
    const recommendedRule = result.data.recommended_rule_id || result.data.recommended_rule;
    const recommendedReason = result.data.recommended_reason || result.data.reason || "";
    const timepointRuleMap = buildPerTimepointRuleMap(result.data);
    if (params.rule_version === "自动择优" && hasPerTimepointRuleMap(timepointRuleMap)) {
      setActiveRule("分时点自动探索最优规则组合");
      setActiveRuleMode("per_timepoint_best");
      setPerTimepointRuleMap(timepointRuleMap);
      setActiveRuleSource("harness");
      setActiveRuleReason(recommendedReason);
      setLoading(true);
      const [riskResult, profitResult] = await Promise.all([
        loadRisk({
          ...params,
          rule_version: "自动择优",
          rule_mode: "per_timepoint_best",
          per_timepoint_rules: timepointRuleMap,
          active_rule: "per_timepoint_best",
          active_rule_source: "harness"
        }),
        loadRecentBacktestSummary(params.province, "per_timepoint_best")
      ]);
      applyRiskResult(riskResult.data, params.timepoint, selected?.timepoint, params.province);
      setProfitBacktest(profitResult.data);
      applyFallbackState(riskResult.error || profitResult.error);
      setLoading(false);
    } else if (recommendedRule) {
      setActiveRule(recommendedRule);
      setActiveRuleMode("global_rule");
      setPerTimepointRuleMap({});
      setActiveRuleSource("harness");
      setActiveRuleReason(recommendedReason);
      setLoading(true);
      const [riskResult, profitResult] = await Promise.all([
        loadRisk({
          ...params,
          rule_version: recommendedRule,
          active_rule: recommendedRule,
          active_rule_source: "harness"
        }),
        loadRecentBacktestSummary(params.province, recommendedRule)
      ]);
      applyRiskResult(riskResult.data, params.timepoint, selected?.timepoint, params.province);
      setProfitBacktest(profitResult.data);
      applyFallbackState(riskResult.error || profitResult.error);
      setLoading(false);
    }
    const logResult = await loadAgentLogs(result.data.task_id);
    setLogs(logResult.data);
    applyFallbackState(result.error || logResult.error);
    setLogs((current) => [
      {
        id: `harness-done-${Date.now()}`,
        timestamp: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
        actor: "规则选择器",
        message: `自动探索完成，${
          params.rule_version === "自动择优" && hasPerTimepointRuleMap(timepointRuleMap)
            ? "主图已切换为分时点最优规则组合"
            : `推荐规则 ${result.data.recommended_rule_id}`
        }`,
        status: "done"
      },
      ...current.map((log) =>
        log.status === "running" ? { ...log, status: "done" as const } : log
      )
    ]);
    setHarnessLoading(false);
  };

  const handleDiagnose = () => {
    document.getElementById("diagnostics-panel")?.scrollIntoView({ block: "center" });
    setDiagnosticsHighlighted(true);
    if (diagnosticsTimer.current) {
      window.clearTimeout(diagnosticsTimer.current);
    }
    diagnosticsTimer.current = window.setTimeout(() => setDiagnosticsHighlighted(false), 1600);
  };

  const handleSelect = async (item: RiskTimepoint) => {
    setSelected(item);
    setDiagnosticsLoading(true);
    const diagnosticRule = activeRuleMode === "per_timepoint_best" ? item.rule_version : activeRule;
    const result = await loadDiagnostics({ ...params, rule_version: diagnosticRule }, item.timepoint, item.diagnostics);
    const nextItem = { ...item, diagnostics: result.data };
    setSelected(nextItem);
    setRiskDaily((current) => ({
      ...current,
      items: current.items.map((riskItem) =>
        riskItem.timepoint === item.timepoint ? nextItem : riskItem
      )
    }));
    applyFallbackState(result.error);
    setDiagnosticsLoading(false);
  };

  const handleGenerateReport = async () => {
    setReportLoading(true);
    setLogs((current) => [
      {
        id: `report-${Date.now()}`,
        timestamp: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
        actor: "报告服务",
        message: `生成 PDF 报告：${params.province} ${params.target_date} ${selected?.timepoint ?? params.timepoint}`,
        status: "running"
      },
      ...current
    ]);
    const result = await generateReportPdf({ ...params, rule_version: activeRule }, selected?.timepoint);
    if (result.error) {
      setFallbackWarning("报告生成失败");
      setErrorMessage(result.error);
      setLogs((current) =>
        current.map((log) =>
          log.id.startsWith("report-")
            ? { ...log, message: `PDF 报告生成失败：${result.error}`, status: "pending" as const }
            : log
        )
      );
      setReportLoading(false);
      return;
    }
    const url = window.URL.createObjectURL(result.data.blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = result.data.fileName;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
    setLogs((current) =>
      current.map((log) =>
        log.id.startsWith("report-")
          ? { ...log, message: `PDF 报告已生成：${result.data.fileName}`, status: "done" as const }
          : log
      )
    );
    setReportLoading(false);
  };

  const handleRunProfitBacktest = async () => {
    setBacktestLoading(true);
    const selectedBacktestRule = isAutoDynamicRule(params.rule_version) ? "自动择优" : params.rule_version;
    const profitResult = await runProfitEvaluation({
      province: params.province,
      start_date: backtestStartDate,
      end_date: backtestEndDate,
      rule_version: selectedBacktestRule,
      timepoint: "all",
      backtest_mode: "current_best_replay"
    });
    setProfitBacktest(profitResult.data);
    setLogs((current) => [
      {
        id: `profit-backtest-${Date.now()}`,
        timestamp: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
        actor: "收益回测",
        message: `刷新收益回测：${params.province} ${backtestStartDate} 至 ${backtestEndDate}，对象 ${backtestTargetLabel(selectedBacktestRule)}`,
        status: "done"
      },
      ...current
    ]);
    applyFallbackState(profitResult.error);
    setBacktestLoading(false);
  };

  const handleExportBacktest = () => {
    const isAutoBacktest = profitBacktest.backtest_target === "auto_dynamic_selection" || isAutoDynamicRule(profitBacktest.rule_version);
    const selectedWindow = `${backtestStartDate} 至 ${backtestEndDate}`;
    const actualWindow =
      profitBacktest.actual_window?.start_date && profitBacktest.actual_window?.end_date
        ? `${profitBacktest.actual_window.start_date} 至 ${profitBacktest.actual_window.end_date}`
        : profitBacktest.verified_start_date && profitBacktest.verified_end_date
          ? `${profitBacktest.verified_start_date} 至 ${profitBacktest.verified_end_date}`
          : "-";
    const rows = [
      ["字段", "值"],
      ["省份", profitBacktest.province || params.province],
      ["回测对象", isAutoBacktest ? "自动探索动态择优策略" : `指定规则回测：${profitBacktest.rule_version || params.rule_version}`],
      ["策略模式", isAutoBacktest ? "自动探索动态择优" : "指定单一规则"],
      ["验证方式", profitBacktest.backtest_mode === "walk_forward" ? "逐日前推验证" : "历史表现回看"],
      ["规则展示名称", profitBacktest.rule_display_name || (isAutoBacktest ? "分时点自动探索最优规则组合" : params.rule_version)],
      ["选择日期范围", selectedWindow],
      ["实际可用窗口", actualWindow],
      ["回测窗口", profitBacktest.window || selectedWindow],
      ["交易次数", String(profitBacktest.trade_count ?? 0)],
      ["方向准确率", percent(profitBacktest.direction_accuracy)],
      ["累计方向收益", numberText(profitBacktest.total_pnl)],
      ["单次平均收益", numberText(profitBacktest.avg_pnl_per_trade)],
      ["最大收益", numberText(profitBacktest.max_gain)],
      ["最大亏损", numberText(profitBacktest.max_loss)],
      ["样本不足率", percent(profitBacktest.insufficient_sample_rate)],
      ["零价差率", percent(profitBacktest.zero_spread_rate)],
      ["交易次数定义", "交易次数指当前窗口内有明确预测方向且可计算真实价差收益的有效记录数。"],
      ["回测对象说明", isAutoBacktest ? "本次回测对象为自动探索动态择优策略。系统按日期和时点使用自动探索推荐规则生成方向判断。" : "本次回测对象为指定单一规则。所选窗口内所有目标日期和时点统一使用该规则生成方向判断。"],
      ["收益说明", "当前收益用于评估方向判断的历史表现，不代表最终交易结算结果。"],
      ["验证说明", "当前为历史表现回看，不代表逐日滚动交易验证。"],
      [],
      ["交易明细"],
      ["省份", "目标日期", "时点", "回测对象", "规则模式", "实际使用规则", "正价差概率", "负价差概率", "预测方向", "实际日前价格", "实际实时价格", "实际价差", "实际方向", "方向系数", "方向收益", "是否盈利", "样本数", "备注"],
      ...(profitBacktest.trade_records ?? []).map((row) => [
        row.province,
        row.target_date,
        row.timepoint,
        row.backtest_target || "",
        row.rule_mode || "",
        row.selected_rule,
        row.prob_positive === null || row.prob_positive === undefined ? "" : String(row.prob_positive),
        row.prob_negative === null || row.prob_negative === undefined ? "" : String(row.prob_negative),
        row.predicted_direction,
        row.actual_dayahead_price === null || row.actual_dayahead_price === undefined ? "" : String(row.actual_dayahead_price),
        row.actual_realtime_price === null || row.actual_realtime_price === undefined ? "" : String(row.actual_realtime_price),
        row.actual_spread === null || row.actual_spread === undefined ? "" : String(row.actual_spread),
        row.actual_direction,
        String(row.direction),
        row.strategy_pnl === null || row.strategy_pnl === undefined ? "" : String(row.strategy_pnl),
        row.is_profitable === null || row.is_profitable === undefined ? "" : row.is_profitable ? "是" : "否",
        String(row.sample_count),
        row.fallback_reason
      ])
    ];
    const csv = rows
      .map((row) => row.map((cell) => `"${String(cell).replaceAll('"', '""')}"`).join(","))
      .join("\n");
    const blob = new Blob([`\uFEFF${csv}`], { type: "text/csv;charset=utf-8" });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `backtest-summary-${params.province}-${backtestStartDate}-${backtestEndDate}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  };

  const handleRunAttribution = async () => {
    setAttributionLoading(true);
    setLogs((current) => [
      {
        id: `attribution-running-${Date.now()}`,
        timestamp: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
        actor: "归因分析",
        message: "基于历史偏差案例和市场证据生成归因假设；假设不会直接修改规则。",
        status: "running"
      },
      ...current
    ]);
    const result = await runAttributionHypothesis({
      province: params.province,
      limit: 50
    });
    setAttributionRun(result.data);
    setAttributionHypotheses(result.data.hypotheses ?? []);
    setLogs((current) => [
      {
        id: `attribution-done-${Date.now()}`,
        timestamp: new Date().toLocaleTimeString("zh-CN", { hour12: false }),
        actor: "归因分析",
        message: `归因分析已生成 ${
          result.data.hypotheses?.length ?? 0
        } 条待验证假设，等待规则探索与历史校验。`,
        status: "done"
      },
      ...current.map((log) =>
        log.id.startsWith("attribution-running-") ? { ...log, status: "done" as const } : log
      )
    ]);
    applyFallbackState(result.error);
    setAttributionLoading(false);
  };

  const queryPanel = (
    <QueryPanel
      params={params}
      loading={loading}
      harnessLoading={harnessLoading}
      reportLoading={reportLoading}
      showTimepointField={page !== "dashboard"}
      showDiagnoseButton={page === "risk-query"}
      showReportButton={page === "dashboard" || page === "risk-query" || page === "reports"}
      onParamsChange={handleParamsChange}
      onQuery={handleQuery}
      onHarnessRun={handleHarnessRun}
      onDiagnose={handleDiagnose}
      onGenerateReport={handleGenerateReport}
    />
  );

  const riskGrid = (
    <div className="flex flex-col gap-5">
      <ProbabilityChart data={riskDaily} />
      <RiskOverviewTable
        items={visibleItems}
        selectedTimepoint={selected?.timepoint ?? ""}
        activeRule={activeRule}
        activeRuleMode={activeRuleMode}
        activeRuleSource={activeRuleSource}
        activeRuleReason={activeRuleReason}
        onSelect={handleSelect}
      />
      {page === "risk-query" ? (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,0.75fr)_minmax(0,1.25fr)]">
        {page === "risk-query" && selected ? (
          <TimepointDetailCard item={selected} />
        ) : null}
        {page === "risk-query" && !selected ? (
          <section className="console-card rounded-lg p-4 text-sm text-slate-300">
            当前查询没有返回可展示的时点数据。
          </section>
        ) : null}
        </div>
      ) : null}
    </div>
  );

  return (
    <main className="mx-auto flex max-w-[1500px] flex-col gap-5 px-4 py-6 lg:px-6">
      <Header />
      {page === "dashboard" ? null : <AppNavigation />}
      {fallbackWarning && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          {fallbackWarning}
          {errorMessage && <span className="ml-2 text-amber-700">原因：{errorMessage}</span>}
        </div>
      )}

      {page === "dashboard" && (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_230px]">
          <div className="flex min-w-0 flex-col gap-5">
            {queryPanel}
            <DashboardRiskBoard data={riskDaily} />
            {riskGrid}
            <DashboardRiskSummary
              activeRule={activeRule}
              activeRuleMode={activeRuleMode}
              activeRuleSource={activeRuleSource}
              activeRuleReason={activeRuleReason}
              profitBacktest={profitBacktest}
            />
          </div>
          <aside className="hidden lg:block">
            <AppNavigation variant="side" />
          </aside>
        </div>
      )}

      {page === "risk-query" && (
        <>
          {queryPanel}
          {riskGrid}
          {selected ? (
            <DiagnosticsPanel
              diagnostics={selected.diagnostics}
              highlighted={diagnosticsHighlighted}
              loading={diagnosticsLoading}
            />
          ) : null}
        </>
      )}

      {page === "harness" && (
        <>
          {queryPanel}
          <HarnessSummaryCard data={harness} loading={harnessLoading} />
          <HarnessComparison data={harness} loading={harnessLoading} candidateDefaultCollapsed />
          <AgentTimeline logs={logs} />
        </>
      )}

      {page === "backtest" && (
        <>
          <BacktestFilterPanel
            params={params}
            startDate={backtestStartDate}
            endDate={backtestEndDate}
            loading={backtestLoading}
            onParamsChange={handleParamsChange}
            onStartDateChange={setBacktestStartDate}
            onEndDateChange={setBacktestEndDate}
            onRunBacktest={handleRunProfitBacktest}
            onExportBacktest={handleExportBacktest}
          />
          <ProfitBacktestSummary data={profitBacktest} activeRule={activeRule} activeRuleMode={activeRuleMode} activeRuleSource={activeRuleSource} />
        </>
      )}

      {page === "attribution" && (
        <>
          <section className="console-card rounded-lg p-4">
            <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
              <div>
                <h2 className="text-lg font-semibold text-white">归因实验说明</h2>
                <p className="mt-2 text-sm leading-6 text-slate-300">
                  归因分析只提出假设，所有假设必须经过规则探索和历史校验后才可采纳。这里展示待验证、验证中、已验证、已拒绝状态，不展示为最终结论。
                </p>
                {attributionRun ? (
                  <div className="mt-3 rounded-md border border-line bg-slate-950/40 px-3 py-2 text-sm leading-6 text-slate-300">
                    <span className="font-semibold text-white">归因生成状态：</span>
                    {attributionRun.source === "llm" ? "已生成" : "已生成示例假设"}
                    <span className="mx-2 text-slate-600">|</span>
                    <span className="font-semibold text-white">运行状态：</span>
                    {attributionRun.status === "completed" ? "完成" : "待完善"}
                  </div>
                ) : null}
              </div>
              <button
                className="rounded-md border border-cyan-300/40 bg-cyan-400/10 px-4 py-2 text-sm font-semibold text-cyan-50 hover:bg-cyan-400/20 disabled:cursor-not-allowed disabled:opacity-60"
                onClick={handleRunAttribution}
                disabled={attributionLoading}
              >
                {attributionLoading ? "生成归因假设中" : "生成归因假设"}
              </button>
            </div>
          </section>
          <AttributionEvidencePanel evidence={attributionEvidence} />
          <AttributionHypothesisPanel hypotheses={attributionHypotheses} />
          <AgentTimeline logs={logs} />
        </>
      )}

      {page === "market-events" && <MarketEventsPanel province={params.province} />}

      {page === "reports" && (
        <>
          {queryPanel}
          <ReportsCenter
            params={params}
            selected={selected}
            reportLoading={reportLoading}
            onGenerateReport={handleGenerateReport}
          />
          <AgentTimeline logs={logs} />
        </>
      )}
      <FengXiaoxianWidget
        page={page}
        province={params.province}
        date={params.target_date}
        timepoint={params.timepoint}
      />
    </main>
  );
}
