import type { ActiveRuleMode, ProfitBacktestSummary as ProfitBacktestSummaryData } from "@/types";

interface ProfitBacktestSummaryProps {
  data: ProfitBacktestSummaryData;
  activeRule: string;
  activeRuleMode: ActiveRuleMode;
  activeRuleSource: "manual" | "harness";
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

function backtestModeText(value: string) {
  const labels: Record<string, string> = {
    prediction_records: "历史预测记录验证",
    existing_prediction_records: "历史预测记录验证",
    current_best_replay: "历史表现回看",
    current_best: "当前可用最优规则历史表现回看",
    walk_forward: "逐日前推验证"
  };
  return labels[value] || value || "-";
}

export function ProfitBacktestSummary({ data, activeRule, activeRuleMode, activeRuleSource }: ProfitBacktestSummaryProps) {
  const isPredictionRecordMode = data.backtest_mode === "prediction_records" || data.backtest_mode === "existing_prediction_records";
  const hasNoVerifiedWindow = isPredictionRecordMode && (data.window === "暂无已验证记录" || data.message?.includes("暂无已验证"));
  const isNoPredictionRecords = data.status === "no_prediction_records";
  const isActualMissing = data.status === "actual_missing";
  const isPartial = data.status === "partial";
  const isUnavailable = data.status === "unavailable";
  const isFailed = data.status === "failed" || data.status === "error";
  const isEmpty = (data.trade_count ?? 0) === 0 && (data.evaluated_count ?? 0) === 0;
  const isAutoDynamic =
    data.backtest_target === "auto_dynamic_selection" ||
    data.strategy_mode === "auto_dynamic_selection" ||
    data.uses_per_timepoint_rules ||
    (!data.backtest_target && activeRuleMode === "per_timepoint_best") ||
    (!data.backtest_target && ["auto", "自动择优", "mixed", "per_timepoint_best", "auto_dynamic_selection"].includes(data.rule_version || activeRule));
  const strategyName = isAutoDynamic ? "自动探索动态择优策略" : data.strategy_name || `指定规则回测：${data.rule_version || activeRule}`;
  const ruleDisplayName = isAutoDynamic ? "分时点自动探索最优规则组合" : data.rule_display_name || data.rule_version || activeRule || "-";
  const backtestMode = data.backtest_mode || "current_best_replay";
  const selectedWindow =
    data.requested_start_date && data.requested_end_date
      ? `${data.requested_start_date} 至 ${data.requested_end_date}`
      : data.window || "-";
  const actualWindow =
    data.actual_window?.start_date && data.actual_window?.end_date
      ? `${data.actual_window.start_date} 至 ${data.actual_window.end_date}`
      : data.verified_start_date && data.verified_end_date
        ? `${data.verified_start_date} 至 ${data.verified_end_date}`
        : "暂无可用记录窗口";
  const metrics = [
    { label: "交易次数", value: String(data.trade_count ?? 0) },
    { label: "累计方向收益", value: numberText(data.total_pnl) },
    { label: "单次平均收益", value: numberText(data.avg_pnl_per_trade) },
    { label: "最大亏损", value: numberText(data.max_loss) },
    { label: "样本不足占比", value: percent(data.insufficient_sample_rate) },
    { label: "盈亏比", value: numberText(data.profit_factor) }
  ];

  return (
    <section className="console-card rounded-lg p-5">
      <div className="mb-4 flex flex-col gap-2 md:flex-row md:items-end md:justify-between">
        <div>
          <h2 className="text-xl font-semibold text-slate-950">收益回测摘要</h2>
          <p className="mt-1 text-sm text-slate-600">
            当前回测对象：{isAutoDynamic ? "自动探索动态择优策略" : `指定规则 ${ruleDisplayName}`}；选择窗口：{selectedWindow}
          </p>
          <p className="mt-1 text-xs leading-5 text-slate-500">
            策略模式：{isAutoDynamic ? "自动探索动态择优" : "指定单一规则"}；验证方式：{backtestModeText(backtestMode)}；实际可用窗口：{actualWindow}
          </p>
        </div>
        {isAutoDynamic ? (
          <span className="self-start rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700 md:self-auto">
            当前收益回测基于自动探索动态择优策略
          </span>
        ) : activeRuleSource === "harness" ? (
          <span className="self-start rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700 md:self-auto">
            当前收益回测基于统一规则：{ruleDisplayName}
          </span>
        ) : (
          <span className="self-start rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-semibold text-slate-600 md:self-auto">
            当前收益回测基于统一规则：{ruleDisplayName}
          </span>
        )}
      </div>
      {isAutoDynamic && (
        <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm leading-6 text-emerald-800">
          当前收益回测基于自动探索动态择优策略：系统按日期和时点使用推荐规则生成方向判断，并基于真实日前-实时价差评估历史表现。
          {activeRuleMode === "per_timepoint_best" && data.backtest_mode !== "prediction_records" ? "当前收益回测与主图一致，均基于分时点自动探索最优规则组合。" : ""}
        </div>
      )}
      {data.coverage_message && (
        <div className="mb-4 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm leading-6 text-slate-600">
          {data.coverage_message}
        </div>
      )}
      {isNoPredictionRecords || hasNoVerifiedWindow ? (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm leading-6 text-amber-800">
          <p>当前窗口内暂无预测记录，暂无法计算收益回测。</p>
          <ol className="mt-2 list-decimal space-y-1 pl-5 text-amber-800/90">
            <li>前往“风险查询”页运行风险查询；</li>
            <li>系统保存该次历史预测结果；</li>
            <li>返回本页点击“运行收益回测”；</li>
            <li>系统读取真实日前/实时价格并生成收益摘要。</li>
          </ol>
          <a
            className="mt-3 inline-flex rounded-md border border-amber-200 bg-white px-3 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-100"
            href="/risk-query"
          >
            前往风险查询页生成预测记录
          </a>
        </div>
      ) : isActualMissing ? (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm leading-6 text-amber-800">
          已找到预测记录，但真实日前/实时价格缺失，收益回测暂不可用。缺失真实结果不会被填成 0。
        </div>
      ) : isPartial ? (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm leading-6 text-amber-800">
          当前收益回测部分可用，部分时点真实价格缺失或样本不足。
        </div>
      ) : isFailed ? (
        <div className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm leading-6 text-rose-800">
          收益回测执行失败。{data.message || "请检查后端日志。"}
        </div>
      ) : isUnavailable ? (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm leading-6 text-amber-800">
          当前窗口无法形成有效收益回测结果。可能原因是真实价格缺失、规则不可用或样本不足。
        </div>
      ) : isEmpty ? (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm leading-6 text-amber-800">
          暂无收益回测数据。请先完成风险查询并保存历史预测结果，再运行真实价格校验。
        </div>
      ) : null}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        {metrics.map((metric) => (
          <div key={metric.label} className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm">
            <p className="text-xs text-slate-500">{metric.label}</p>
            <p className="mt-2 text-lg font-semibold text-slate-950">{metric.value}</p>
          </div>
        ))}
      </div>
      <p className="mt-3 text-xs leading-5 text-slate-500">
        {data.message || "当前结果基于历史预测记录与真实价格结果校验。"}
      </p>
      <p className="mt-2 text-xs leading-5 text-slate-500">
        交易次数指当前窗口内有明确预测方向且可计算真实价差表现的有效记录数。
      </p>
      <p className="mt-2 text-xs leading-5 text-slate-500">
        当前收益用于评估方向判断的历史表现，不代表最终交易结算结果。
      </p>
    </section>
  );
}
