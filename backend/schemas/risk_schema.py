from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


Source = Literal[
    "real",
    "real_empty",
    "real_unparsed",
    "backend_fallback",
    "frontend_fallback",
    "mock",
    "pending",
    "cached",
]


class Diagnostics(BaseModel):
    initial_samples: int = 0
    same_hour_samples: int = 0
    date_range_filtered_samples: int = 0
    holiday_filtered_samples: int = 0
    bidding_space_filtered_samples: int = 0
    renewable_filtered_samples: int = 0
    ens_weather_filtered_samples: int = 0
    ens_weather_filter_applied: bool = False
    ens_weather_available: bool = False
    ens_weather_source_table: str = ""
    ens_weather_last_error: str = ""
    ens_weather_similarity_note: str = ""
    ens_weather_filter_threshold: float | None = None
    public_thermal_clearing_available: bool = False
    public_thermal_clearing_source_table: str = ""
    public_thermal_clearing_filter_applied: bool = False
    public_thermal_clearing_filtered_samples: int = 0
    public_thermal_clearing_note: str = ""
    target_public_thermal_clearing_energy_mwh: float | None = None
    target_public_thermal_unit_count: float | None = None
    final_samples: int = 0
    positive_count: int = 0
    negative_count: int = 0
    neutral_count: int = 0
    valid_count: int = 0
    before_filter_count: int = 0
    base_sample_count: int = 0
    renewable_filter_applied: bool = False
    after_renewable_sample_count: int = 0
    dropped_most_step: str = ""
    fallback_triggered: bool = False
    fallback_reason: str = ""
    fallback_detail: str = ""
    sample_quality_comment: str = ""
    sample_window_mode: str = ""
    sample_window_start_date: str | None = None
    sample_window_end_date: str | None = None
    allowed_sample_months: list[str] = Field(default_factory=list)
    actual_history_days_loaded: int | None = None
    actual_sample_count_before_filter: int | None = None
    used_full_history: bool | None = False
    bidding_space_formula: str | None = None
    bidding_space_source_table: str | None = None
    bidding_space_alg_id: int | None = None
    target_bidding_space_mw: float | None = None
    target_new_energy_mw: float | None = None
    renewable_scale: float | None = None
    renewable_loaded: bool | None = None
    target_new_energy_actual_mw: float | None = None
    target_new_energy_deviation_mw: float | None = None
    target_load_mw: float | None = None
    target_load_actual_mw: float | None = None
    target_load_deviation_mw: float | None = None
    time_96_filter: list[str] = Field(default_factory=list)
    forecast_rows_loaded: int | None = None
    nonmarket_source_table: str | None = None
    load_alg_id: int | None = None
    wind_alg_id: int | None = None
    solar_alg_id: int | None = None
    tieline_alg_id: int | None = None
    nonmarket_alg_id: int | None = None


class SpreadDistributionBin(BaseModel):
    bin_start: float
    bin_end: float
    bin_mid: float
    frequency: int


class SpreadDistribution(BaseModel):
    sample_count: int = 0
    bin_count: int = 0
    bins: list[SpreadDistributionBin] = Field(default_factory=list)
    zero: float = 0.0
    left_var_95: float | None = None
    left_cvar_95: float | None = None
    right_var_95: float | None = None
    right_cvar_95: float | None = None
    min_spread: float | None = None
    max_spread: float | None = None


class RiskTimepoint(BaseModel):
    province: str
    target_date: str
    timepoint: str
    prob_positive: float | None
    prob_negative: float | None
    probability_type: Literal["historical_frequency"] = "historical_frequency"
    direction_level: str
    direction_advantage: float | None
    sample_count: int
    confidence: str
    action_suggestion: str
    rule_version: str
    fallback_triggered: bool
    explain_text: str
    diagnostics: Diagnostics
    risk_score: int | None = None
    risk_level: str | None = None
    direction: str | None = None
    recommendation: str | None = None
    reason_tags: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    spread_distribution: SpreadDistribution | None = None


class RiskOverall(BaseModel):
    risk_score: int | None = None
    risk_level: str = "--"
    high_risk_slots_count: int = 0
    recommended_slots: list[str] = Field(default_factory=list)
    overall_confidence: str = "待补充"
    data_status: str = "待补充"
    missing_fields: list[str] = Field(default_factory=list)


class RiskSlotSummary(BaseModel):
    positive_slots_count: int = 0
    negative_slots_count: int = 0
    neutral_slots_count: int = 0
    low_confidence_slots_count: int = 0
    recommended_slots: list[str] = Field(default_factory=list)
    caution_slots: list[str] = Field(default_factory=list)
    observe_slots: list[str] = Field(default_factory=list)


class DataQuality(BaseModel):
    status: Literal["ok", "warning", "error"] = "ok"
    selected_province: str = ""
    report_province: str = ""
    weather_source_province: str = ""
    bidding_space_source_province: str = ""
    renewable_source_province: str = ""
    load_source_province: str = ""
    slot_count: int = 0
    missing_slots: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    mismatches: list[str] = Field(default_factory=list)


class TopRiskSlot(BaseModel):
    date: str = ""
    timepoint: str = ""
    risk_score: int | None = None
    risk_level: str = "--"
    direction: str = "--"
    prob_positive: float | None = None
    prob_negative: float | None = None
    price: float | None = None
    bidding_space: float | None = None
    renewable_forecast: float | None = None
    renewable_actual: float | None = None
    renewable_deviation: float | None = None
    load_forecast: float | None = None
    load_actual: float | None = None
    load_deviation: float | None = None
    backtest_direction_accuracy: float | None = None
    sample_count: int | None = None
    reason_tags: list[str] = Field(default_factory=list)


class DailyRiskSummary(BaseModel):
    date: str
    average_risk_score: float | None = None
    max_risk_score: int | None = None
    high_risk_slots_count: int = 0
    recommended_slots_count: int = 0
    direction_accuracy: float | None = None
    strong_signal_accuracy: float | None = None
    direction_pnl: float | None = None
    data_status: str = "待验证"
    run_status: str = "待验证"


class RiskQueryRequest(BaseModel):
    province: str
    target_date: str
    timepoint: str = Field(default="all")
    rule_version: str = Field(default="auto")
    rule_mode: Literal["global_rule", "per_timepoint_best"] = Field(default="global_rule")
    per_timepoint_rules: dict[str, str] = Field(default_factory=dict)
    active_rule: str | None = None
    active_rule_source: Literal["manual", "harness"] | None = None
    x: float = 1.0
    m: float = 0.95
    relax_filter: bool = False
    sample_window_mode: str = "online"
    allowed_sample_months: list[str] | None = None


class RiskQueryResponse(BaseModel):
    request_id: str
    province: str
    target_date: str
    rule_version: str
    selected_rule_version: str
    active_rule_mode: Literal["global_rule", "per_timepoint_best"] = "global_rule"
    daily_explanation: str
    source: Source
    status: str = "done"
    task_id: str | None = None
    cache_key: str | None = None
    cached_from_source: Source | None = None
    cached_at: str | None = None
    cache_ttl_seconds: int | None = None
    cache_age_seconds: float | None = None
    fallback_reason: str = ""
    probability_type: Literal["historical_frequency"] = "historical_frequency"
    effective_sample_window: dict | None = None
    actual_history_days_loaded: int | None = None
    actual_sample_count_before_filter: int | None = None
    used_full_history: bool | None = False
    fallback_detail: str = ""
    overall: RiskOverall | None = None
    summary: RiskSlotSummary | None = None
    data_quality: DataQuality | None = None
    slot_results: list[RiskTimepoint] = Field(default_factory=list)
    top_risk_slots: list[TopRiskSlot] = Field(default_factory=list)
    daily_summary_14d: list[DailyRiskSummary] = Field(default_factory=list)
    items: list[RiskTimepoint]
    logs: list["AgentLog"] = Field(default_factory=list)


class RiskDiagnoseRequest(BaseModel):
    province: str
    target_date: str
    timepoint: str
    rule_version: str = Field(default="auto")


class RiskDiagnoseResponse(BaseModel):
    province: str
    target_date: str
    timepoint: str
    source: Source
    diagnostics: Diagnostics
    logs: list["AgentLog"] = Field(default_factory=list)


class HarnessRunRequest(BaseModel):
    province: str
    target_date: str
    timepoint: str = Field(default="all")
    backtest_window: str = Field(default="recent_14_days")
    candidate_rules: list[str] = Field(default_factory=list)
    experiment_suggestions: list[dict] = Field(default_factory=list)


class ReportGenerateRequest(BaseModel):
    province: str
    target_date: str
    timepoint: str = Field(default="all")
    rule_version: str = Field(default="auto")
    selected_timepoint: str | None = None
    backtest_window: str = Field(default="recent_14_days")
    candidate_rules: list[str] = Field(default_factory=list)


class HarnessResult(BaseModel):
    rule_id: str
    rule_name: str
    total_accuracy: float
    strong_signal_accuracy: float
    sample_coverage: float
    insufficient_sample_rate: float
    calibration_status: str
    score: float
    recommend_status: str
    direction_accuracy: float | None = None
    sample_count: int | None = None
    insufficient_rate: float | None = None
    profit_score: float | None = None
    calibration_monotonicity: str | None = None
    features: list[str] = Field(default_factory=list)
    is_tradeable: bool | None = None


class TimepointRuleRecommendation(BaseModel):
    timepoint: str
    recommended_rule_id: str = ""
    recommended_rule_name: str = ""
    key_factors: list[str] = Field(default_factory=list)
    direction_accuracy: float = 0.0
    score: float = 0.0
    total_accuracy: float = 0.0
    strong_signal_accuracy: float = 0.0
    sample_count: int = 0
    sample_coverage: float = 0.0
    insufficient_rate: float = 1.0
    insufficient_sample_rate: float = 1.0
    profit_score: float = 0.0
    calibration_monotonicity: str = ""
    is_tradeable: bool = False
    feature_values: dict = Field(default_factory=dict)
    reason: str = ""
    explain_text: str = ""


class HarnessRunResponse(BaseModel):
    task_id: str
    status: str
    source: Source
    updated_at: str = ""
    params: dict = Field(default_factory=dict)
    is_demo_result: bool = False
    recommended_rule: str = ""
    recommended_rule_id: str = ""
    reason: str = ""
    recommended_reason: str = ""
    results: list[HarnessResult]
    timepoint_recommendations: list[TimepointRuleRecommendation] = Field(default_factory=list)
    timepoint_best_rules: list[TimepointRuleRecommendation] = Field(default_factory=list)
    progress: float = 0.0
    message: str = ""
    cache_key: str | None = None
    cached_at: str | None = None
    cache_age_seconds: float | None = None
    logs: list["AgentLog"] = Field(default_factory=list)


class BacktestSummary(BaseModel):
    province: str
    backtest_period: str
    rule_version: str = ""
    total_direction_accuracy: float
    strong_signal_accuracy: float
    insufficient_sample_rate: float
    calibration_trend: str
    acceptance_status: str
    rules_compared: int
    source: Source
    reason: str = ""
    is_demo_result: bool = False
    logs: list["AgentLog"] = Field(default_factory=list)


class AgentLog(BaseModel):
    id: str
    timestamp: str
    actor: str
    message: str
    status: str


class AgentLogsResponse(BaseModel):
    source: Source
    logs: list[AgentLog]


class HealthResponse(BaseModel):
    status: str
    service: str
    risk_engine_status: Literal["connected", "fallback"]
    source: Source
    logs: list[AgentLog] = Field(default_factory=list)
