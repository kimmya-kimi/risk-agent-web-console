import { CheckCircle2, CircleAlert } from "lucide-react";
import type { BacktestSummaryResponse } from "@/types";

interface BacktestAcceptanceProps {
  data: BacktestSummaryResponse;
}

export function BacktestAcceptance({ data }: BacktestAcceptanceProps) {
  return (
    <section className="console-card rounded-lg p-4">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-white">回测验收</h2>
          <p className="mt-1 text-sm text-slate-400">回测周期：{data.backtest_period}</p>
        </div>
        <span className="rounded-full border border-emerald-400/35 bg-emerald-400/10 px-3 py-1 text-sm text-emerald-100">
          {data.acceptance_status}
        </span>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {data.metrics.map((metric) => (
          <div key={metric.key} className="rounded-md border border-line bg-slate-950/45 p-3">
            <div className="flex items-start justify-between gap-3">
              <div className="text-sm text-slate-300">{metric.label}</div>
              {metric.passed ? (
                <CheckCircle2 className="shrink-0 text-emerald-300" size={18} />
              ) : (
                <CircleAlert className="shrink-0 text-amber-300" size={18} />
              )}
            </div>
            <div className="mt-3 text-2xl font-semibold text-white">{metric.value}</div>
            <div className="mt-2 text-xs text-slate-400">阈值：{metric.threshold}</div>
          </div>
        ))}
      </div>
    </section>
  );
}
