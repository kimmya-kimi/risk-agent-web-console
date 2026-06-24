import type { Diagnostics } from "@/types";

interface DiagnosticsPanelProps {
  diagnostics: Diagnostics;
  highlighted: boolean;
  loading?: boolean;
}

const baseSteps = [
  ["初始样本", "initial_samples"],
  ["同小时筛选", "same_hour_samples"],
  ["日期范围筛选", "date_range_filtered_samples"],
  ["节假日筛选", "holiday_filtered_samples"],
  ["竞价空间筛选", "bidding_space_filtered_samples"],
  ["新能源筛选", "renewable_filtered_samples"],
  ["最终样本", "final_samples"]
] as const;

export function DiagnosticsPanel({ diagnostics, highlighted, loading = false }: DiagnosticsPanelProps) {
  const steps = diagnostics.public_thermal_clearing_filter_applied
    ? [
        baseSteps[0],
        baseSteps[2],
        baseSteps[3],
        baseSteps[1],
        ["火电出清筛选", "public_thermal_clearing_filtered_samples"],
        baseSteps[6]
      ] as const
    : diagnostics.ens_weather_filter_applied
    ? [
        baseSteps[0],
        baseSteps[2],
        baseSteps[3],
        baseSteps[1],
        ["ENS气象筛选", "ens_weather_filtered_samples"],
        baseSteps[6]
      ] as const
    : baseSteps;

  return (
    <section
      id="diagnostics-panel"
      className={`console-card rounded-lg p-4 transition ${
        highlighted ? "ring-2 ring-amber-300/70" : "ring-0"
      }`}
    >
      <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-lg font-semibold text-white">样本筛选诊断</h2>
          <p className="mt-1 text-sm text-slate-400">按风险计算诊断结果展示每一步样本收缩</p>
        </div>
        {loading && (
          <span className="rounded-full border border-cyan-300/40 bg-cyan-300/10 px-3 py-1 text-sm text-cyan-100">
            诊断加载中
          </span>
        )}
        {diagnostics.final_samples < 20 && (
          <span className="rounded-full border border-amber-300/40 bg-amber-300/10 px-3 py-1 text-sm text-amber-100">
            低可信提醒：最终样本数少于 20
          </span>
        )}
      </div>
      <div className="grid gap-3 lg:grid-cols-7">
        {steps.map(([label, key], index) => {
          const value = diagnostics[key] ?? 0;
          const isDropStep = diagnostics.dropped_most_step === label;
          return (
            <div key={key} className="relative rounded-md border border-line bg-slate-950/45 p-3">
              <div className="text-xs text-slate-400">{index + 1}. {label}</div>
              <div className="mt-2 text-2xl font-semibold text-white">{value}</div>
              {isDropStep && (
                <div className="mt-2 rounded bg-rose-400/15 px-2 py-1 text-xs text-rose-100">筛掉最多</div>
              )}
            </div>
          );
        })}
      </div>
      <div className="mt-4 grid gap-3 md:grid-cols-3">
        <div className="rounded-md border border-line bg-slate-950/40 p-3">
          <div className="text-xs text-slate-400">筛掉最多步骤</div>
          <div className="mt-1 font-semibold text-rose-100">{diagnostics.dropped_most_step}</div>
        </div>
        <div className="rounded-md border border-line bg-slate-950/40 p-3">
          <div className="text-xs text-slate-400">是否触发放宽</div>
          <div className={diagnostics.fallback_triggered ? "mt-1 font-semibold text-amber-200" : "mt-1 font-semibold text-emerald-100"}>
            {diagnostics.fallback_triggered ? "是" : "否"}
          </div>
        </div>
        <div className="rounded-md border border-line bg-slate-950/40 p-3">
          <div className="text-xs text-slate-400">放宽原因</div>
          <div className="mt-1 text-sm text-slate-200">{diagnostics.fallback_reason || "未触发放宽条件"}</div>
        </div>
      </div>
      <p className="mt-4 rounded-md border border-line bg-slate-950/40 px-3 py-2 text-sm text-slate-200">
        {diagnostics.sample_quality_comment}
      </p>
    </section>
  );
}
