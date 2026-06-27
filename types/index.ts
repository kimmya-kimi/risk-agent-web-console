export type Province = "宁夏" | "山东" | "甘肃" | "河北南网" | "新疆";

export type TimepointOption = "全日" | `${string}:00`;

export type RuleVersion = string;

export type ConsoleMode = "查询" | "诊断" | "自动探索" | "回测";

export type ActiveRuleMode = "global_rule" | "per_timepoint_best";

export type DirectionLevel = "强正向" | "弱正向" | "中性" | "弱负向" | "强负向";

export type Confidence = "高" | "中" | "低";

export type RiskLevel = "低" | "中" | "高" | "极高" | "--";

export interface Diagnostics {
  initial_samples: number;
  same_hour_samples: number;
  date_range_filtered_samples: number;
  holiday_filtered_samples: number;
  bidding_space_filtered_samples: number;
  renewable_filtered_samples: number;
  ens_weather_filtered_samples?: number;
  ens_weather_filter_applied?: boolean;
  ens_weather_available?: boolean;
  ens_weather_source_table?: string;
  ens_weather_last_error?: string;
  ens_weather_similarity_note?: string;
  ens_weather_filter_threshold?: number | null;
  public_thermal_clearing_available?: boolean;
  public_thermal_clearing_source_table?: string;
  public_thermal_clearing_filter_applied?: boolean;
  public_thermal_clearing_filtered_samples?: number;
  public_thermal_clearing_note?: string;
  target_public_thermal_clearing_energy_mwh?: number | null;
  target_public_thermal_unit_count?: number | null;
  final_samples: number;
  dropped_most_step: string;
  fallback_triggered: boolean;
  fallback_reason: string;
  sample_quality_comment: string;
  target_bidding_space_mw?: number | null;
  target_new_energy_mw?: number | null;
  target_new_energy_actual_mw?: number | null;
  target_new_energy_deviation_mw?: number | null;
  target_load_mw?: number | null;
  target_load_actual_mw?: number | null;
  target_load_deviation_mw?: number | null;
}

export interface SpreadDistributionBin {
  bin_start: number;
  bin_end: number;
  bin_mid: number;
  frequency: number;
}

export interface SpreadDistribution {
  sample_count: number;
  bin_count: number;
  bins: SpreadDistributionBin[];
  zero: number;
  left_var_95?: number | null;
  left_cvar_95?: number | null;
  right_var_95?: number | null;
  right_cvar_95?: number | null;
  min_spread?: number | null;
  max_spread?: number | null;
}

export interface RiskTimepoint {
  province: string;
  target_date: string;
  timepoint: string;
  prob_positive: number | null;
  prob_negative: number | null;
  direction_level: DirectionLevel;
  direction_advantage: number;
  sample_count: number;
  confidence: Confidence;
  action_suggestion: string;
  rule_version: string;
  fallback_triggered: boolean;
  explain_text: string;
  diagnostics: Diagnostics;
  risk_score?: number | null;
  risk_level?: RiskLevel | string | null;
  direction?: string | null;
  recommendation?: string | null;
  reason_tags?: string[];
  missing_fields?: string[];
  spread_distribution?: SpreadDistribution | null;
}

export interface RiskOverall {
  risk_score: number | null;
  risk_level: RiskLevel | string;
  high_risk_slots_count: number;
  recommended_slots: string[];
  overall_confidence: string;
  data_status: string;
  missing_fields: string[];
}

export interface RiskSlotSummary {
  positive_slots_count: number;
  negative_slots_count: number;
  neutral_slots_count: number;
  low_confidence_slots_count: number;
  recommended_slots: string[];
  caution_slots: string[];
  observe_slots: string[];
}

export interface DataQuality {
  status: "ok" | "warning" | "error";
  selected_province: string;
  report_province: string;
  weather_source_province: string;
  bidding_space_source_province: string;
  renewable_source_province: string;
  load_source_province: string;
  slot_count: number;
  missing_slots: string[];
  warnings: string[];
  mismatches: string[];
}

export interface TopRiskSlot {
  date: string;
  timepoint: string;
  risk_score: number | null;
  risk_level: RiskLevel | string;
  direction: string;
  prob_positive: number | null;
  prob_negative: number | null;
  price?: number | null;
  bidding_space?: number | null;
  renewable_forecast?: number | null;
  renewable_actual?: number | null;
  renewable_deviation?: number | null;
  load_forecast?: number | null;
  load_actual?: number | null;
  load_deviation?: number | null;
  backtest_direction_accuracy?: number | null;
  sample_count?: number | null;
  reason_tags: string[];
}

export interface DailyRiskSummary {
  date: string;
  average_risk_score: number | null;
  max_risk_score: number | null;
  high_risk_slots_count: number;
  recommended_slots_count: number;
  direction_accuracy?: number | null;
  strong_signal_accuracy?: number | null;
  direction_pnl?: number | null;
  data_status: string;
  run_status: string;
}

export interface RiskQueryRequest {
  province: string;
  target_date: string;
  timepoint: string;
  rule_version: string;
  rule_mode?: ActiveRuleMode;
  per_timepoint_rules?: Record<string, string>;
  active_rule?: string | null;
  active_rule_source?: "manual" | "harness" | null;
}

export interface RiskQueryResponse {
  request_id: string;
  province: string;
  target_date: string;
  rule_version?: string;
  selected_rule_version: string;
  active_rule_mode?: ActiveRuleMode;
  daily_explanation: string;
  overall?: RiskOverall | null;
  summary?: RiskSlotSummary | null;
  data_quality?: DataQuality | null;
  slot_results?: RiskTimepoint[];
  top_risk_slots?: TopRiskSlot[];
  daily_summary_14d?: DailyRiskSummary[];
  items: RiskTimepoint[];
}

export type RiskDailyResponse = RiskQueryResponse;

export interface RiskDiagnoseRequest {
  province: string;
  target_date: string;
  timepoint: string;
  rule_version: string;
}

export interface RiskDiagnoseResponse {
  province: string;
  target_date: string;
  timepoint: string;
  diagnostics: Diagnostics;
}

export interface HarnessResult {
  rule_id: string;
  rule_name: string;
  total_accuracy: number;
  strong_signal_accuracy: number;
  sample_coverage: number;
  insufficient_sample_rate: number;
  calibration_status: string;
  score: number;
  recommend_status: "推荐" | "候选" | "不推荐";
  direction_accuracy?: number;
  sample_count?: number;
  insufficient_rate?: number;
  profit_score?: number;
  calibration_monotonicity?: string;
  features?: string[];
  is_tradeable?: boolean;
}

export type HarnessRuleResult = HarnessResult;

export interface HarnessRunRequest {
  province: string;
  target_date: string;
  timepoint: string;
  candidate_rules: string[];
  experiment_suggestions?: ExperimentSuggestion[];
}

export interface TimepointRuleRecommendation {
  timepoint: string;
  recommended_rule_id: string;
  recommended_rule_name: string;
  key_factors?: string[];
  direction_accuracy?: number;
  score: number;
  total_accuracy: number;
  strong_signal_accuracy: number;
  sample_count?: number;
  sample_coverage: number;
  insufficient_rate?: number;
  insufficient_sample_rate: number;
  profit_score?: number;
  calibration_monotonicity?: string;
  is_tradeable?: boolean;
  feature_values?: Record<string, unknown>;
  reason: string;
  explain_text?: string;
}

export interface ReportGenerateRequest {
  province: string;
  target_date: string;
  timepoint: string;
  rule_version: string;
  selected_timepoint?: string;
  backtest_window?: string;
  candidate_rules?: string[];
}

export interface HarnessRunResponse {
  task_id: string;
  status: string;
  source?: string;
  progress?: number;
  message?: string;
  recommended_rule?: string;
  recommended_rule_id: string;
  reason?: string;
  recommended_reason: string;
  results: HarnessResult[];
  timepoint_recommendations?: TimepointRuleRecommendation[];
  timepoint_best_rules?: TimepointRuleRecommendation[];
}

export type HarnessResultResponse = HarnessRunResponse;

export interface BacktestMetric {
  key: string;
  label: string;
  value: string;
  threshold: string;
  passed: boolean;
}

export interface BacktestSummary {
  province: string;
  backtest_period: string;
  rule_version?: string;
  total_direction_accuracy: number;
  strong_signal_accuracy: number;
  insufficient_sample_rate: number;
  calibration_trend: string;
  acceptance_status: string;
  rules_compared: number;
  source?: string;
  reason?: string;
  is_demo_result?: boolean;
}

export interface BacktestSummaryResponse {
  province?: string;
  backtest_period: string;
  acceptance_status: string;
  metrics: BacktestMetric[];
}

export interface ProfitBacktestSummary {
  province: string;
  rule_version: string;
  backtest_target?: "auto_dynamic_selection" | "single_rule" | string;
  strategy_name?: string;
  strategy_mode?: "auto_dynamic_selection" | "single_rule" | "global_rule" | "default" | "fallback" | string;
  backtest_mode?: "prediction_records" | "existing_prediction_records" | "current_best_replay" | "current_best" | "walk_forward" | string;
  pnl_mode?: string;
  rule_display_name?: string;
  uses_per_timepoint_rules?: boolean;
  window: string;
  requested_start_date?: string;
  requested_end_date?: string;
  actual_window?: {
    start_date: string;
    end_date: string;
  };
  verified_start_date?: string;
  verified_end_date?: string;
  coverage_message?: string;
  warnings?: string[];
  record_count: number;
  actual_outcome_count?: number;
  error_case_count?: number;
  missing_actual_count?: number;
  evaluated_count: number;
  trade_count: number;
  correct_count: number;
  wrong_count: number;
  win_rate: number | null;
  direction_accuracy: number | null;
  total_pnl: number | null;
  avg_pnl_per_trade: number | null;
  max_gain: number | null;
  max_loss: number | null;
  profit_factor: number | null;
  insufficient_sample_rate: number | null;
  actual_missing_rate?: number | null;
  zero_spread_rate?: number | null;
  strong_signal_accuracy: number | null;
  status?: "available" | "no_prediction_records" | "actual_missing" | "partial" | "unavailable" | "running" | "failed" | "error";
  summary?: Partial<ProfitBacktestSummary>;
  trade_records?: ProfitTradeRecord[];
  pnl_by_timepoint?: ProfitByTimepoint[];
  pnl_by_rule?: ProfitByRule[];
  source?: string;
  limit_days?: number;
  message?: string;
}

export interface ProfitTradeRecord {
  province: string;
  target_date: string;
  timepoint: string;
  backtest_target?: string;
  strategy_name?: string;
  rule_mode?: string;
  selected_rule: string;
  rule_source: string;
  prediction_mode?: string;
  prob_positive: number | null;
  prob_negative: number | null;
  predicted_direction: "positive" | "negative" | "neutral" | "insufficient" | string;
  actual_dayahead_price: number | null;
  actual_realtime_price: number | null;
  actual_spread: number | null;
  actual_direction: "positive" | "negative" | "neutral" | "missing" | string;
  direction: 1 | -1 | 0 | number;
  strategy_pnl: number | null;
  is_profitable: boolean | null;
  sample_count: number;
  source: string;
  fallback_reason: string;
  actual_missing?: boolean;
  zero_spread?: boolean;
  diagnostics_summary?: string;
}

export interface ProfitByTimepoint {
  timepoint: string;
  total_pnl: number;
  trade_count: number;
  win_rate: number | null;
  avg_pnl: number | null;
  max_gain: number | null;
  max_loss: number | null;
  actual_missing_rate: number | null;
}

export interface ProfitByRule {
  rule_version: string;
  rule_source: string;
  selected_count: number;
  total_pnl: number;
  win_rate: number | null;
  avg_pnl: number | null;
  max_gain: number | null;
  max_loss: number | null;
  actual_missing_rate: number | null;
}

export type HypothesisStatus = "proposed" | "testing" | "validated" | "rejected";

export interface ExperimentSuggestion {
  suggestion_id: string;
  hypothesis_id?: string;
  source: string;
  experiment_name?: string;
  reason: string;
  rule_patch: Record<string, unknown>;
  priority: "high" | "medium" | "low";
  status: HypothesisStatus | "queued" | "tested" | "accepted";
  created_at: string;
  tested_at: string | null;
  result_summary: Record<string, unknown> | null;
}

export type EvidenceType = "rule" | "news" | "data_validation" | "backtest" | "diagnostics";
export type EvidenceSupportLevel = "strong" | "medium" | "weak" | "conflicting";
export type EvidenceVerifiedStatus = "unverified" | "verified" | "deprecated";

export interface AttributionEvidence {
  evidence_id?: string;
  hypothesis_id?: string | null;
  evidence_type: EvidenceType;
  source_record_id?: string;
  source_title: string;
  source_url?: string | null;
  summary: string;
  related_factors: string[];
  support_level: EvidenceSupportLevel;
  verified_status?: EvidenceVerifiedStatus;
  source_type?: string;
  created_at?: string;
}

export interface AttributionHypothesis {
  hypothesis_id: string;
  status: HypothesisStatus;
  source: string;
  source_note?: string;
  summary: string;
  description?: string;
  main_driver: string;
  reasoning?: string;
  supporting_evidence: string[];
  evidence?: AttributionEvidence[];
  confidence: number;
  affected_provinces?: string[];
  affected_timepoints?: string[];
  related_factors?: string[];
  created_at?: string;
  generated_at: string;
  related_error_cases: string[];
  suggested_experiments: ExperimentSuggestion[];
}

export interface RuleRecord {
  rule_id: string;
  title: string;
  province: string[] | "all";
  market_type: string;
  publish_date: string | null;
  effective_date: string | null;
  source_name: string;
  source_url: string | null;
  source_type: "official_rule" | "exchange_notice" | "policy_file" | "manual" | string;
  content_summary: string;
  key_clauses: Array<{
    clause_id: string;
    clause_text: string;
    related_factors: string[];
    impact_direction: "positive_spread" | "negative_spread" | "uncertain" | "unknown";
  }>;
  related_factors: string[];
  tags: string[];
  importance: "high" | "medium" | "low";
  verified_status: EvidenceVerifiedStatus;
  created_at: string;
  updated_at: string;
}

export interface NewsEvent {
  news_id: string;
  title: string;
  province: string[] | "all";
  market_type: string;
  event_date: string;
  publish_date: string | null;
  source_name: string;
  source_url: string | null;
  source_type: "industry_news" | "official_notice" | "weather" | "dispatch" | "manual" | string;
  content_summary: string;
  event_type: string;
  related_factors: string[];
  tags: string[];
  importance: "high" | "medium" | "low";
  verified_status: EvidenceVerifiedStatus;
  created_at: string;
  updated_at: string;
}

export interface NewsCrawlRequest {
  province?: string;
  start_date?: string;
  end_date?: string;
  keywords?: string[];
  source_ids?: string[];
}

export interface NewsCrawlSourceResult {
  source_id: string;
  source_name: string;
  status: "success" | "failed" | "skipped" | string;
  fetched: number;
  saved: number;
  error: string | null;
}

export interface NewsCrawlResponse {
  status: "completed" | "partial" | "failed" | string;
  total_fetched: number;
  total_saved: number;
  sources: NewsCrawlSourceResult[];
  news: NewsEvent[];
}

export interface NewsEventsResponse {
  news: NewsEvent[];
  total: number;
}

export interface EvidenceContextResponse {
  province: string;
  start_date: string;
  end_date: string;
  rules: RuleRecord[];
  news: NewsEvent[];
  data_validation?: AttributionEvidence[];
}

export interface AttributionHypothesesResponse {
  records: AttributionHypothesis[];
  status_machine?: HypothesisStatus[];
  message?: string;
}

export interface AttributionRunResponse {
  run_id: string;
  source?: "llm" | "stub";
  status: "completed" | "fallback" | HypothesisStatus | string;
  llm_status?: string;
  llm_fallback_reason?: string | null;
  message: string;
  context_id: string;
  created_at: string;
  market_event_count?: number;
  summary?: string;
  limitations?: string[];
  hypotheses: AttributionHypothesis[];
  experiment_suggestions?: ExperimentSuggestion[];
  suggested_experiments: ExperimentSuggestion[];
  validation_required: boolean;
}

export interface MarketEvent {
  event_id: string;
  event_date: string;
  event_time: string | null;
  province: string[] | "all";
  market: string | null;
  event_type: string;
  title: string;
  summary: string;
  source_name: string;
  source_url: string | null;
  source_type: "manual" | "official_notice" | "news" | "weather" | "market_rule" | "dispatch" | "other";
  importance: "high" | "medium" | "low";
  affected_factors: string[];
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface MarketEventsResponse {
  events: MarketEvent[];
}

export interface ValidationResult {
  validation_id: string;
  hypothesis_id: string;
  status: "validated" | "rejected";
  tested_rule: string;
  baseline_rule: string;
  delta_pnl: number;
  delta_win_rate: number;
  delta_profit_factor: number;
  validation_summary: string;
  validated_at: string;
}

export interface AgentLog {
  id: string;
  timestamp: string;
  actor: string;
  message: string;
  status: string;
}

export interface AgentLogsResponse {
  logs: AgentLog[];
}

export interface QueryParams {
  province: Province;
  target_date: string;
  timepoint: TimepointOption;
  rule_version: RuleVersion;
  mode: ConsoleMode;
}

export interface DataResult<T> {
  data: T;
  usedMock: boolean;
  error?: string;
}

export type FengXiaoxianState = "idle" | "thinking" | "querying" | "analyzing" | "warning" | "done";

export type FengXiaoxianPageContext =
  | "dashboard"
  | "risk_query"
  | "harness"
  | "backtest"
  | "attribution"
  | "market_events"
  | "reports";

export interface FengXiaoxianEvidence {
  title: string;
  summary: string;
  source?: string;
  url?: string | null;
}

export interface FengXiaoxianTableResult {
  columns: string[];
  rows: Array<Record<string, unknown>>;
}

export interface FengXiaoxianChartResult {
  type: string;
  title: string;
  points?: Array<Record<string, unknown>>;
  rows?: Array<Record<string, unknown>>;
}

export interface FengXiaoxianChatRequest {
  question: string;
  province: string;
  date: string;
  timepoint: string;
  page_context: FengXiaoxianPageContext;
  session_id?: string;
}

export interface FengXiaoxianChatResponse {
  answer: string;
  answer_type:
    | "greeting"
    | "boundary"
    | "factor_impact"
    | "focus_slots"
    | "recommendation"
    | "data_query"
    | "risk_query"
    | "strategy"
    | "rule_selection"
    | "backtest"
    | "attribution"
    | "evidence"
    | "chart_analysis"
    | "report_summary"
    | "unknown";
  confidence: "high" | "medium" | "low";
  related_slots: string[];
  evidence: FengXiaoxianEvidence[];
  table: FengXiaoxianTableResult | null;
  chart_result: FengXiaoxianChartResult | null;
  warning?: string | null;
  source?: "llm" | "template" | string;
  llm_enabled?: boolean;
  llm_called?: boolean;
  llm_skip_reason?: string | null;
  llm_fallback_reason?: string | null;
  token_usage?: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  };
  tool_used?: string;
  tool_status?: "success" | "partial" | "insufficient_data" | "failed" | string;
  tool_result_status?: string;
  session_id?: string;
  intent?: string;
  matched_keywords?: string[];
  analysis_plan?: {
    plan_id?: string;
    intent?: string;
    title?: string;
    objective?: string;
    tools?: string[];
    steps?: Array<
      | string
      | {
          tool?: string;
          reason?: string;
          status?: string;
        }
      | Record<string, unknown>
    >;
    evidence_needed?: string[];
    memory_used?: boolean;
    constraints?: string[];
  };
  memory_used?: boolean;
  memory_turn_count?: number;
  memory_scope?: string;
  follow_up_of?: string | null;
}
