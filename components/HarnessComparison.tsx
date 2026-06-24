import type { HarnessResultResponse } from "@/types";
import { valueLabel } from "@/lib/fieldLabels";

interface HarnessComparisonProps {
  data: HarnessResultResponse;
  loading: boolean;
  candidateDefaultCollapsed?: boolean;
}

function statusText(status: string) {
  const normalized = status.toLowerCase();
  if (normalized === "running") return "运行中";
  if (normalized === "pending" || normalized === "queued") return "等待中";
  if (normalized === "finished" || normalized === "succeeded" || normalized === "done") return "已完成";
  if (normalized === "failed") return "失败";
  if (normalized === "real") return "真实结果";
  if (normalized === "real_partial") return "部分真实";
  if (normalized === "real_empty") return "真实无样本";
  if (normalized === "real_unparsed") return "真实未解析";
  if (normalized === "backend_fallback") return "降级结果";
  if (normalized === "frontend_fallback") return "模拟结果";
  if (normalized === "cached") return "缓存结果";
  if (normalized === "mock") return "模拟模式";
  return valueLabel("status", status) || "待运行";
}

function percent(value: number | undefined) {
  return `${Math.round((value ?? 0) * 100)}%`;
}

export function HarnessComparison({ data, loading, candidateDefaultCollapsed = false }: HarnessComparisonProps) {
  const timepointBestRules = data.timepoint_best_rules?.length
    ? data.timepoint_best_rules
    : data.timepoint_recommendations ?? [];

  return (
    <section className="console-card rounded-lg p-4">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-slate-950">自动探索规则对比</h2>
          <p className="mt-1 text-sm text-slate-500">对候选规则进行历史表现、样本覆盖和方向稳定性比较</p>
        </div>
        <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-600">
          {loading ? "运行中" : statusText(data.status)}
        </span>
      </div>
      <p className="mt-4 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm leading-6 text-emerald-800">
        {data.recommended_reason}
      </p>
      {!!timepointBestRules.length && (
        <div className="mt-4 rounded-md border border-slate-200 bg-white p-3">
          <div className="mb-3">
            <div className="text-sm font-semibold text-slate-950">分时点规则自动探索器</div>
            <div className="mt-1 text-xs text-slate-500">
              自动组合价差延续等特征，为 24 个时点分别选择方向判断规则
            </div>
          </div>
          <div className="table-scrollbar overflow-auto">
            <table className="min-w-[1180px] w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500">
                <tr>
                  <th className="border-b border-line px-3 py-3">时点</th>
                  <th className="border-b border-line px-3 py-3">推荐规则</th>
                  <th className="border-b border-line px-3 py-3">关键因子</th>
                  <th className="border-b border-line px-3 py-3">命中率</th>
                  <th className="border-b border-line px-3 py-3">强信号</th>
                  <th className="border-b border-line px-3 py-3">样本数</th>
                  <th className="border-b border-line px-3 py-3">样本不足率</th>
                  <th className="border-b border-line px-3 py-3">收益评分</th>
                  <th className="border-b border-line px-3 py-3">可交易</th>
                  <th className="border-b border-line px-3 py-3">解释</th>
                </tr>
              </thead>
              <tbody>
                {timepointBestRules.map((item) => (
                  <tr key={item.timepoint} className="hover:bg-slate-50">
                    <td className="border-b border-line px-3 py-3 font-semibold text-slate-950">{item.timepoint}</td>
                    <td className="border-b border-line px-3 py-3 text-sky-700">
                      {item.recommended_rule_name || item.recommended_rule_id || "-"}
                    </td>
                    <td className="border-b border-line px-3 py-3 text-slate-700">
                      {(item.key_factors ?? []).join("、") || "-"}
                    </td>
                    <td className="border-b border-line px-3 py-3">{percent(item.direction_accuracy ?? item.total_accuracy)}</td>
                    <td className="border-b border-line px-3 py-3">{percent(item.strong_signal_accuracy)}</td>
                    <td className="border-b border-line px-3 py-3">{item.sample_count ?? 0}</td>
                    <td className="border-b border-line px-3 py-3">{percent(item.insufficient_rate ?? item.insufficient_sample_rate)}</td>
                    <td className="border-b border-line px-3 py-3">{Math.round(item.profit_score ?? 0)}</td>
                    <td className="border-b border-line px-3 py-3">
                      <span className={`rounded-full border px-2.5 py-1 text-xs ${
                        item.is_tradeable
                          ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                          : "border-amber-200 bg-amber-50 text-amber-700"
                      }`}>
                        {item.is_tradeable ? "可交易" : "观察"}
                      </span>
                    </td>
                    <td className="border-b border-line px-3 py-3 text-xs leading-5 text-slate-600">
                      {item.explain_text || item.reason || "-"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <details className="mt-4 rounded-md border border-slate-200 bg-white p-3" open={!candidateDefaultCollapsed}>
        <summary className="cursor-pointer text-sm font-semibold text-slate-950">
          候选规则明细（{data.results.length} 套）
        </summary>
        <div className="table-scrollbar mt-3 overflow-auto">
          <table className="min-w-[900px] w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500">
              <tr>
                <th className="border-b border-line px-3 py-3">规则编号</th>
                <th className="border-b border-line px-3 py-3">规则名称</th>
                <th className="border-b border-line px-3 py-3">总方向命中率</th>
                <th className="border-b border-line px-3 py-3">强信号命中率</th>
                <th className="border-b border-line px-3 py-3">样本覆盖率</th>
                <th className="border-b border-line px-3 py-3">样本不足率</th>
                <th className="border-b border-line px-3 py-3">概率校准状态</th>
                <th className="border-b border-line px-3 py-3">综合评分</th>
                <th className="border-b border-line px-3 py-3">推荐状态</th>
              </tr>
            </thead>
            <tbody>
              {data.results.map((rule) => {
                const recommended = rule.recommend_status === "推荐";
                return (
                  <tr key={rule.rule_id} className={recommended ? "bg-emerald-50" : "hover:bg-slate-50"}>
                    <td className="border-b border-line px-3 py-3 font-semibold text-slate-950">{rule.rule_id}</td>
                    <td className="border-b border-line px-3 py-3 text-slate-700">{rule.rule_name}</td>
                    <td className="border-b border-line px-3 py-3">{percent(rule.direction_accuracy ?? rule.total_accuracy)}</td>
                    <td className="border-b border-line px-3 py-3">{percent(rule.strong_signal_accuracy)}</td>
                    <td className="border-b border-line px-3 py-3">{percent(rule.sample_coverage)}</td>
                    <td className="border-b border-line px-3 py-3">{percent(rule.insufficient_rate ?? rule.insufficient_sample_rate)}</td>
                    <td className="border-b border-line px-3 py-3">{rule.calibration_status}</td>
                    <td className="border-b border-line px-3 py-3 font-semibold text-sky-700">{rule.score}</td>
                    <td className="border-b border-line px-3 py-3">
                      <span className={`rounded-full border px-2.5 py-1 text-xs ${
                        recommended
                          ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                          : "border-slate-200 bg-slate-50 text-slate-600"
                      }`}>
                        {rule.recommend_status}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}
