import * as api from "@/lib/api";
import { agentLogsMock } from "@/mock/agentLogs";
import { backtestSummaryMock } from "@/mock/backtestSummary";
import { harnessResultsMock } from "@/mock/harnessResults";
import { riskDailyMock } from "@/mock/riskDaily";
import { getCandidateRuleIds, toApiRuleVersion } from "@/services/provinceRules";
import type {
  AgentLog,
  AttributionHypothesis,
  AttributionRunResponse,
  BacktestSummary,
  BacktestSummaryResponse,
  DataResult,
  Diagnostics,
  EvidenceContextResponse,
  HarnessResult,
  HarnessResultResponse,
  ProfitBacktestSummary,
  QueryParams,
  RiskDailyResponse,
  RiskDiagnoseResponse,
  RiskQueryRequest,
  RiskQueryResponse,
  RiskTimepoint
} from "@/types";
import type { ActiveRuleMode } from "@/types";

type RiskLoadParams = QueryParams & {
  active_rule?: string | null;
  active_rule_source?: "manual" | "harness" | null;
  rule_mode?: ActiveRuleMode;
  per_timepoint_rules?: Record<string, string>;
};

function useMockData() {
  return process.env.NEXT_PUBLIC_USE_MOCK === "true";
}

function toApiTimepoint(timepoint: string) {
  return timepoint === "全日" ? "all" : timepoint;
}

function fallbackError(error: unknown) {
  return error instanceof Error ? error.message : "接口请求失败";
}

function withRequestMeta(items: RiskTimepoint[], params: QueryParams) {
  return items.map((item) => ({
    ...item,
    province: params.province,
    target_date: params.target_date
  }));
}

function normalizeRiskResponse(response: RiskQueryResponse, params: QueryParams): RiskDailyResponse {
  const items = response.items ?? [];
  const selectedRule = response.selected_rule_version || response.rule_version || params.rule_version;
  return {
    request_id: response.request_id || `risk-query-${Date.now()}`,
    province: response.province || params.province,
    target_date: response.target_date || params.target_date,
    rule_version: selectedRule,
    selected_rule_version: selectedRule,
    active_rule_mode: response.active_rule_mode,
    daily_explanation:
      response.daily_explanation ||
      "当前查询已返回风险结果，请结合方向概率、样本数和诊断信息综合判断。",
    overall: response.overall ?? null,
    slot_results: response.slot_results ?? items,
    top_risk_slots: response.top_risk_slots ?? [],
    daily_summary_14d: response.daily_summary_14d ?? [],
    items
  };
}

function mockRiskResponse(params: QueryParams): RiskDailyResponse {
  const items = withRequestMeta(riskDailyMock.items, params);
  const filteredItems =
    params.timepoint === "全日" ? items : items.filter((item) => item.timepoint === params.timepoint);
  return {
    ...riskDailyMock,
    province: params.province,
    target_date: params.target_date,
    rule_version: riskDailyMock.selected_rule_version,
    selected_rule_version: riskDailyMock.selected_rule_version,
    items: filteredItems
  };
}

function normalizeHarness(response: HarnessResultResponse): HarnessResultResponse {
  const recommendedRule = response.recommended_rule_id || response.recommended_rule || "";
  const reason = response.recommended_reason || response.reason || "";
  return {
    ...response,
    recommended_rule: response.recommended_rule || recommendedRule,
    recommended_rule_id: recommendedRule,
    reason: response.reason || reason,
    recommended_reason: reason,
    results: response.results ?? [],
    timepoint_recommendations: response.timepoint_recommendations ?? response.timepoint_best_rules ?? [],
    timepoint_best_rules: response.timepoint_best_rules ?? response.timepoint_recommendations ?? []
  };
}

async function pollHarnessResult(taskId: string) {
  let latest = await api.getHarnessResult(taskId);
  for (let attempt = 0; attempt < 40; attempt += 1) {
    if (latest.status === "finished" || latest.status === "failed" || latest.results?.length) {
      return latest;
    }
    await new Promise((resolve) => setTimeout(resolve, 1500));
    latest = await api.getHarnessResult(taskId);
  }
  return latest;
}

function toBacktestView(summary: BacktestSummary): BacktestSummaryResponse {
  return {
    province: summary.province,
    backtest_period: summary.backtest_period,
    acceptance_status: summary.acceptance_status,
    metrics: [
      {
        key: "total_direction_accuracy",
        label: "总方向命中率",
        value: `${Math.round(summary.total_direction_accuracy * 100)}%`,
        threshold: ">= 60%",
        passed: summary.total_direction_accuracy >= 0.6
      },
      {
        key: "strong_signal_accuracy",
        label: "强信号命中率",
        value: `${Math.round(summary.strong_signal_accuracy * 100)}%`,
        threshold: ">= 65%",
        passed: summary.strong_signal_accuracy >= 0.65
      },
      {
        key: "insufficient_sample_rate",
        label: "样本不足占比",
        value: `${Math.round(summary.insufficient_sample_rate * 100)}%`,
        threshold: "<= 20%",
        passed: summary.insufficient_sample_rate <= 0.2
      },
      {
        key: "calibration_trend",
        label: "概率分桶趋势",
        value: summary.calibration_trend,
        threshold: "基本单调",
        passed: summary.calibration_trend === "基本单调"
      },
      {
        key: "candidate_rule_count",
        label: "候选规则自动对比",
        value: `${summary.rules_compared} 套`,
        threshold: ">= 4 套",
        passed: summary.rules_compared >= 4
      }
    ]
  };
}

function mockBacktestSummary(province: string): BacktestSummaryResponse {
  return {
    ...backtestSummaryMock,
    province
  };
}

function makeRiskRequest(params: RiskLoadParams): RiskQueryRequest {
  const perTimepointRules = Object.fromEntries(
    Object.entries(params.per_timepoint_rules ?? {}).map(([timepoint, rule]) => [
      timepoint,
      toApiRuleVersion(rule)
    ])
  );

  return {
    province: params.province,
    target_date: params.target_date,
    timepoint: toApiTimepoint(params.timepoint),
    rule_version: toApiRuleVersion(params.rule_version),
    rule_mode: params.rule_mode ?? "global_rule",
    per_timepoint_rules: perTimepointRules,
    active_rule: params.active_rule ? toApiRuleVersion(params.active_rule) : toApiRuleVersion(params.rule_version),
    active_rule_source: params.active_rule_source ?? null
  };
}

export async function loadRisk(params: RiskLoadParams): Promise<DataResult<RiskDailyResponse>> {
  if (useMockData()) {
    return { data: mockRiskResponse(params), usedMock: true };
  }

  try {
    const response = await api.queryRisk(makeRiskRequest(params));
    return { data: normalizeRiskResponse(response, params), usedMock: false };
  } catch (error) {
    return { data: mockRiskResponse(params), usedMock: true, error: fallbackError(error) };
  }
}

export async function loadDiagnostics(
  params: QueryParams,
  timepoint: string,
  fallback: Diagnostics
): Promise<DataResult<Diagnostics>> {
  if (useMockData()) {
    return { data: fallback, usedMock: true };
  }

  try {
    const response: RiskDiagnoseResponse = await api.diagnoseRisk({
      province: params.province,
      target_date: params.target_date,
      timepoint,
      rule_version: toApiRuleVersion(params.rule_version)
    });
    return { data: response.diagnostics, usedMock: false };
  } catch (error) {
    return { data: fallback, usedMock: true, error: fallbackError(error) };
  }
}

export async function loadHarness(params: QueryParams): Promise<DataResult<HarnessResultResponse>> {
  if (useMockData()) {
    return { data: harnessResultsMock, usedMock: true };
  }

  try {
    let response = await api.runHarness({
      province: params.province,
      target_date: params.target_date,
      timepoint: toApiTimepoint(params.timepoint),
      candidate_rules: getCandidateRuleIds(params.province)
    });
    if (response.source === "pending" && response.task_id) {
      response = await pollHarnessResult(response.task_id);
    }
    return { data: normalizeHarness(response), usedMock: false };
  } catch (error) {
    return { data: harnessResultsMock, usedMock: true, error: fallbackError(error) };
  }
}

export async function loadBacktestSummary(province: string): Promise<DataResult<BacktestSummaryResponse>> {
  if (useMockData()) {
    return { data: mockBacktestSummary(province), usedMock: true };
  }

  try {
    const response = await api.getBacktestSummary({ province });
    return { data: toBacktestView(response), usedMock: false };
  } catch (error) {
    return { data: mockBacktestSummary(province), usedMock: true, error: fallbackError(error) };
  }
}

function emptyProfitSummary(province: string, ruleVersion: string): ProfitBacktestSummary {
  const isAutoDynamic = ruleVersion === "per_timepoint_best" || ruleVersion === "auto" || ruleVersion === "自动择优";
  return {
    province,
    rule_version: ruleVersion,
    backtest_target: isAutoDynamic ? "auto_dynamic_selection" : "single_rule",
    strategy_name: isAutoDynamic ? "自动探索动态择优策略" : `指定规则回测：${ruleVersion}`,
    strategy_mode: isAutoDynamic ? "auto_dynamic_selection" : "single_rule",
    backtest_mode: "current_best_replay",
    pnl_mode: "direction_spread",
    rule_display_name: isAutoDynamic ? "分时点自动探索最优规则组合" : `指定规则回测：${ruleVersion}`,
    uses_per_timepoint_rules: isAutoDynamic,
    window: "",
    requested_start_date: "",
    requested_end_date: "",
    actual_window: { start_date: "", end_date: "" },
    verified_start_date: "",
    verified_end_date: "",
    coverage_message: "当前所选窗口内没有可计算真实价差收益的记录。",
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
    actual_missing_rate: null,
    zero_spread_rate: null,
    strong_signal_accuracy: null,
    status: "unavailable",
    source: "frontend_empty",
    message: "暂无收益回测数据。"
  };
}

export async function loadRecentBacktestSummary(
  province: string,
  ruleVersion: string,
  limitDays = 30,
  dateRange?: { start_date?: string; end_date?: string }
): Promise<DataResult<ProfitBacktestSummary>> {
  if (useMockData()) {
    return { data: emptyProfitSummary(province, ruleVersion), usedMock: true };
  }

  try {
    const response = await api.getRecentBacktestSummary({
      province,
      rule_version: toApiRuleVersion(ruleVersion),
      start_date: dateRange?.start_date,
      end_date: dateRange?.end_date,
      limit_days: limitDays
    });
    return { data: response, usedMock: false };
  } catch (error) {
    return { data: emptyProfitSummary(province, ruleVersion), usedMock: true, error: fallbackError(error) };
  }
}

export async function runProfitEvaluation(params: {
  province: string;
  start_date: string;
  end_date: string;
  rule_version: string;
  timepoint?: string;
  backtest_mode?: string;
}): Promise<DataResult<ProfitBacktestSummary>> {
  if (useMockData()) {
    return { data: emptyProfitSummary(params.province, params.rule_version), usedMock: true };
  }

  try {
    const response = await api.runProfitEvaluation({
      province: params.province,
      start_date: params.start_date,
      end_date: params.end_date,
      rule_version: toApiRuleVersion(params.rule_version),
      timepoint: params.timepoint ?? "all",
      backtest_mode: params.backtest_mode ?? "current_best_replay"
    });
    return { data: response, usedMock: false };
  } catch (error) {
    return {
      data: {
        ...emptyProfitSummary(params.province, params.rule_version),
        status: "error",
        message: fallbackError(error)
      },
      usedMock: true,
      error: fallbackError(error)
    };
  }
}

function mockAttributionHypotheses(): AttributionHypothesis[] {
  return [
    {
      hypothesis_id: "hyp-demo-spread-continuation",
      status: "proposed",
      source: "mock",
      summary: "近7日价差延续可能解释部分方向错误。",
      main_driver: "spread_continuation",
      supporting_evidence: ["Mock 模式下的归因假设示例，不代表真实结论。"],
      confidence: 0.52,
      generated_at: new Date().toISOString(),
      related_error_cases: [],
      suggested_experiments: [
        {
          suggestion_id: "sug-demo-spread-continuation",
          hypothesis_id: "hyp-demo-spread-continuation",
          source: "mock",
          reason: "新增近7日同小时正价差占比，与 baseline 规则比较收益和覆盖率。",
          rule_patch: { add_features: ["last_7_days_same_hour_positive_ratio"] },
          priority: "medium",
          status: "proposed",
          created_at: new Date().toISOString(),
          tested_at: null,
          result_summary: null
        }
      ]
    }
  ];
}

export async function loadAttributionHypotheses(): Promise<DataResult<AttributionHypothesis[]>> {
  if (useMockData()) {
    return { data: mockAttributionHypotheses(), usedMock: true };
  }

  try {
    const response = await api.getRecentAttributionHypotheses({ limit: 6 });
    return { data: response.records ?? [], usedMock: false };
  } catch (error) {
    return { data: [], usedMock: true, error: fallbackError(error) };
  }
}

export async function runAttributionHypothesis(params: {
  province?: string;
  limit?: number;
  context_id?: string;
  context?: Record<string, unknown>;
  error_case_ids?: string[];
}): Promise<DataResult<AttributionRunResponse>> {
  if (useMockData()) {
    const hypotheses = mockAttributionHypotheses();
    const suggestions = hypotheses.flatMap((hypothesis) => hypothesis.suggested_experiments ?? []);
    return {
      data: {
        run_id: `mock-attribution-${Date.now()}`,
        source: "stub",
        status: "fallback",
        llm_status: "mock",
        llm_fallback_reason: "NEXT_PUBLIC_USE_MOCK=true",
        message: "当前为前端 mock 模式，仅展示归因假设结构示例。",
        context_id: "",
        created_at: new Date().toISOString(),
        hypotheses,
        experiment_suggestions: suggestions,
        suggested_experiments: suggestions,
        validation_required: true
      },
      usedMock: true
    };
  }

  try {
    const response = await api.runAttributionHypothesis(params);
    return { data: response, usedMock: false };
  } catch (error) {
    const hypotheses = mockAttributionHypotheses();
    const suggestions = hypotheses.flatMap((hypothesis) => hypothesis.suggested_experiments ?? []);
    return {
      data: {
        run_id: `frontend-attribution-fallback-${Date.now()}`,
        source: "stub",
        status: "fallback",
        llm_status: "frontend_fallback",
        llm_fallback_reason: fallbackError(error),
        message: "归因接口请求失败，当前仅展示本地结构示例。",
        context_id: "",
        created_at: new Date().toISOString(),
        hypotheses,
        experiment_suggestions: suggestions,
        suggested_experiments: suggestions,
        validation_required: true
      },
      usedMock: true,
      error: fallbackError(error)
    };
  }
}

export async function loadEvidenceContext(params: {
  province: string;
  start_date: string;
  end_date: string;
  factor?: string;
  factors?: string;
}): Promise<DataResult<EvidenceContextResponse>> {
  const empty: EvidenceContextResponse = {
    province: params.province,
    start_date: params.start_date,
    end_date: params.end_date,
    rules: [],
    news: [],
    data_validation: []
  };
  if (useMockData()) {
    return { data: empty, usedMock: true };
  }

  try {
    const response = await api.getEvidenceContext(params);
    return {
      data: {
        ...empty,
        ...response,
        rules: response.rules ?? [],
        news: response.news ?? [],
        data_validation: response.data_validation ?? []
      },
      usedMock: false
    };
  } catch (error) {
    return { data: empty, usedMock: true, error: fallbackError(error) };
  }
}

export async function loadAgentLogs(taskId: string): Promise<DataResult<AgentLog[]>> {
  if (useMockData()) {
    return { data: agentLogsMock, usedMock: true };
  }

  try {
    const response = await api.getAgentLogs({ task_id: taskId });
    return { data: response.logs, usedMock: false };
  } catch (error) {
    return { data: agentLogsMock, usedMock: true, error: fallbackError(error) };
  }
}

export async function generateReportPdf(
  params: QueryParams,
  selectedTimepoint?: string
): Promise<DataResult<{ blob: Blob; fileName: string }>> {
  try {
    const response = await api.generateReport({
      province: params.province,
      target_date: params.target_date,
      timepoint: toApiTimepoint(params.timepoint),
      rule_version: toApiRuleVersion(params.rule_version),
      selected_timepoint: selectedTimepoint,
      backtest_window: "recent_14_days",
      candidate_rules: getCandidateRuleIds(params.province)
    });
    return { data: response, usedMock: false };
  } catch (error) {
    return {
      data: {
        blob: new Blob([], { type: "application/pdf" }),
        fileName: `risk-report-${Date.now()}.pdf`
      },
      usedMock: true,
      error: fallbackError(error)
    };
  }
}

export function markRecommendedResult(results: HarnessResult[], recommendedRule: string) {
  return results.map((result) => ({
    ...result,
    recommend_status:
      result.rule_id === recommendedRule ? ("推荐" as const) : result.recommend_status
  }));
}
