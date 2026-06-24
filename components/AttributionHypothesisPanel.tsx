import type { AttributionHypothesis } from "@/types";
import { fieldLabel, valueLabel } from "@/lib/fieldLabels";

interface AttributionHypothesisPanelProps {
  hypotheses: AttributionHypothesis[];
}

const statusText: Record<string, string> = {
  proposed: "待验证",
  testing: "验证中",
  validated: "已验证",
  rejected: "已拒绝"
};

const statusClass: Record<string, string> = {
  proposed: "border-sky-400/40 bg-sky-400/10 text-sky-100",
  testing: "border-amber-400/40 bg-amber-400/10 text-amber-100",
  validated: "border-emerald-400/40 bg-emerald-400/10 text-emerald-100",
  rejected: "border-rose-400/40 bg-rose-400/10 text-rose-100"
};

function impactText(hypothesis: AttributionHypothesis) {
  const firstExperiment = hypothesis.suggested_experiments?.[0];
  const resultSummary = firstExperiment?.result_summary;
  if (hypothesis.status === "validated" && resultSummary && "delta_pnl" in resultSummary) {
    return `收益变化 ${String(resultSummary.delta_pnl)}`;
  }
  if (hypothesis.status === "rejected" && resultSummary && "delta_pnl" in resultSummary) {
    return `验证未改善：${String(resultSummary.delta_pnl)}`;
  }
  return firstExperiment?.reason || "等待规则探索与历史校验";
}

export function AttributionHypothesisPanel({ hypotheses }: AttributionHypothesisPanelProps) {
  const hasRealLlm = hypotheses.some((hypothesis) => hypothesis.source === "llm");
  const hasFallback = hypotheses.some((hypothesis) => hypothesis.source === "llm_stub");
  const llmStatus = hasRealLlm ? "已生成" : hasFallback ? "示例生成" : "待生成";
  const experimentCount = hypotheses.reduce((count, hypothesis) => count + (hypothesis.suggested_experiments?.length || 0), 0);

  return (
    <section className="console-card rounded-lg p-5">
      <div className="mb-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xl font-semibold text-white">归因实验状态</h2>
          <div className="flex flex-wrap gap-2 text-xs font-semibold">
            <span className="rounded-full border border-cyan-400/30 bg-cyan-400/10 px-3 py-1 text-cyan-100">
              归因状态：{llmStatus}
            </span>
            <span className="rounded-full border border-slate-600/70 bg-slate-900/70 px-3 py-1 text-slate-200">
              实验建议：{experimentCount}
            </span>
          </div>
        </div>
        <p className="mt-1 text-sm text-slate-400">
          归因分析仅提出假设，所有假设必须经规则探索和历史校验后才可采纳；这里不展示为结论。
        </p>
      </div>
      {hypotheses.length ? (
        <div className="grid gap-3 lg:grid-cols-3">
          {hypotheses.map((hypothesis) => (
            <div key={hypothesis.hypothesis_id} className="rounded-lg border border-slate-700/70 bg-slate-950/40 p-4">
              <div className="mb-3 flex items-center justify-between gap-3">
                <span className="text-xs text-slate-500">{hypothesis.main_driver || "-"}</span>
                <span className={`rounded-full border px-2.5 py-1 text-xs font-semibold ${statusClass[hypothesis.status] ?? statusClass.proposed}`}>
                  {statusText[hypothesis.status] ?? valueLabel("hypothesis_status", hypothesis.status)}
                </span>
              </div>
              <div className="mb-2 text-xs text-slate-500">
                {fieldLabel("hypothesis_id")}：{hypothesis.hypothesis_id}
              </div>
              <p className="text-sm font-semibold leading-6 text-slate-100">{hypothesis.summary}</p>
              {hypothesis.evidence?.length ? (
                <p className="mt-3 line-clamp-2 text-xs leading-5 text-slate-400">
                  {fieldLabel("evidence")}：{hypothesis.evidence.map((item) => item.source_title || item.summary).join("；")}
                </p>
              ) : null}
              <p className="mt-3 line-clamp-3 text-xs leading-5 text-slate-400">{impactText(hypothesis)}</p>
              <p className="mt-3 text-xs text-slate-500">
                {fieldLabel("confidence_score")}：{Math.round((hypothesis.confidence || 0) * 100)}%；{fieldLabel("suggested_experiments")}：{hypothesis.suggested_experiments?.length || 0} 个；该值不代表真实可信度。
              </p>
            </div>
          ))}
        </div>
      ) : (
        <div className="rounded-lg border border-slate-700/70 bg-slate-950/40 p-4 text-sm text-slate-400">
          暂无归因假设。需要先积累历史偏差案例，再生成待验证假设。
        </div>
      )}
    </section>
  );
}
