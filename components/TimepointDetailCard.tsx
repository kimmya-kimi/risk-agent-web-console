import type { RiskTimepoint } from "@/types";

interface TimepointDetailCardProps {
  item: RiskTimepoint;
}

function metric(label: string, value: string, tone = "text-white") {
  return (
    <div className="rounded-md border border-line bg-slate-950/40 p-3">
      <div className="text-xs text-slate-400">{label}</div>
      <div className={`mt-1 text-lg font-semibold ${tone}`}>{value}</div>
    </div>
  );
}

function percent(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `${Math.round(value * 100)}%`;
}

export function TimepointDetailCard({ item }: TimepointDetailCardProps) {
  return (
    <section className="console-card rounded-lg p-4">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-white">单时点详情</h2>
          <p className="mt-1 text-sm text-slate-400">{item.timepoint} · {item.rule_version}</p>
        </div>
        <span className="rounded-full border border-cyan-400/30 bg-cyan-400/10 px-3 py-1 text-sm text-cyan-100">
          {item.direction_level}
        </span>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {metric("风险分", item.risk_score === null || item.risk_score === undefined ? "--" : String(item.risk_score), "text-white")}
        {metric("风险等级", item.risk_level || "--", "text-cyan-100")}
        {metric("正价差概率", percent(item.prob_positive), "text-emerald-200")}
        {metric("负价差概率", percent(item.prob_negative), "text-rose-200")}
        {metric("方向优势度", percent(item.direction_advantage), "text-cyan-100")}
        {metric("样本数", String(item.sample_count), item.sample_count < 20 ? "text-amber-200" : "text-white")}
        {metric("可信度", item.confidence, item.confidence === "低" ? "text-amber-200" : "text-white")}
        {metric("交易建议", item.action_suggestion, "text-emerald-100")}
        {metric("规则版本", item.rule_version.replace(" 同月", "\n同月"), "text-slate-100")}
      </div>
      <div className="mt-4 rounded-md border border-line bg-slate-950/40 p-4">
        <div className="mb-2 text-xs text-slate-400">原因标签</div>
        {item.reason_tags?.length ? (
          <div className="flex flex-wrap gap-2">
            {item.reason_tags.map((tag) => (
              <span key={tag} className="rounded-full border border-cyan-200/20 bg-cyan-300/10 px-2.5 py-1 text-xs text-cyan-50">
                {tag}
              </span>
            ))}
          </div>
        ) : (
          <p className="text-sm text-slate-500">--</p>
        )}
      </div>
      <div className="mt-4 rounded-md border border-line bg-slate-950/40 p-4">
        <div className="mb-2 text-xs text-slate-400">解释说明</div>
        <p className="text-sm leading-6 text-slate-200">{item.explain_text}</p>
      </div>
    </section>
  );
}
