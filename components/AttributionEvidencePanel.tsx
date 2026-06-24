import type { AttributionEvidence, EvidenceContextResponse, NewsEvent, RuleRecord } from "@/types";
import { evidenceTypeLabel, importanceLabel, valueLabel, verifiedStatusLabel } from "@/lib/fieldLabels";

interface AttributionEvidencePanelProps {
  evidence: EvidenceContextResponse;
}

const supportText: Record<string, string> = {
  strong: "强",
  medium: "中",
  weak: "弱",
  conflicting: "冲突"
};

function FactorTags({ factors }: { factors?: string[] }) {
  if (!factors?.length) {
    return <span className="text-xs text-slate-500">未标注因子</span>;
  }
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      {factors.slice(0, 5).map((factor) => (
        <span key={factor} className="rounded-full border border-slate-600/70 bg-slate-900/70 px-2 py-1 text-xs text-slate-300">
          {factor}
        </span>
      ))}
    </div>
  );
}

function RuleCard({ rule }: { rule: RuleRecord }) {
  return (
    <article className="rounded-lg border border-slate-700/70 bg-slate-950/40 p-4">
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-sm font-semibold leading-6 text-slate-100">{rule.title}</h3>
        <span className="shrink-0 rounded-full border border-cyan-400/30 bg-cyan-400/10 px-2 py-1 text-xs text-cyan-100">
          规则
        </span>
      </div>
      <p className="mt-2 line-clamp-3 text-xs leading-5 text-slate-400">{rule.content_summary || "暂无摘要"}</p>
      <div className="mt-3 grid gap-1 text-xs text-slate-500">
        <span>生效日期：{rule.effective_date || rule.publish_date || "-"}</span>
        <span>来源名称：{rule.source_name || "-"} · 核验状态：{verifiedStatusLabel(rule.verified_status)}</span>
        <span>重要性：{importanceLabel(rule.importance)}</span>
      </div>
      <FactorTags factors={rule.related_factors} />
    </article>
  );
}

function NewsCard({ news }: { news: NewsEvent }) {
  const supportLevel = news.verified_status === "verified" ? "中" : "弱";
  return (
    <article className="rounded-lg border border-slate-700/70 bg-slate-950/40 p-4">
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-sm font-semibold leading-6 text-slate-100">{news.title}</h3>
        <span className="shrink-0 rounded-full border border-amber-400/30 bg-amber-400/10 px-2 py-1 text-xs text-amber-100">
          新闻
        </span>
      </div>
      <p className="mt-2 line-clamp-3 text-xs leading-5 text-slate-400">{news.content_summary || "暂无摘要"}</p>
      <div className="mt-3 grid gap-1 text-xs text-slate-500">
        <span>事件日期：{news.event_date || news.publish_date || "-"}</span>
        <span>来源名称：{news.source_name || "-"} · 核验状态：{verifiedStatusLabel(news.verified_status)}</span>
        <span>证据强度：{supportLevel}；未核验新闻不得作为强证据</span>
        <span>事件类型：{valueLabel("event_type", news.event_type)}</span>
      </div>
      <FactorTags factors={news.related_factors} />
    </article>
  );
}

function DataValidationCard({ item }: { item: AttributionEvidence }) {
  return (
    <article className="rounded-lg border border-slate-700/70 bg-slate-950/40 p-4">
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-sm font-semibold leading-6 text-slate-100">{item.source_title || "数据验证证据"}</h3>
        <span className="shrink-0 rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2 py-1 text-xs text-emerald-100">
          {evidenceTypeLabel(item.evidence_type)} · {supportText[item.support_level] ?? item.support_level}
        </span>
      </div>
      <p className="mt-2 line-clamp-3 text-xs leading-5 text-slate-400">{item.summary || "暂无摘要"}</p>
      <FactorTags factors={item.related_factors} />
    </article>
  );
}

export function AttributionEvidencePanel({ evidence }: AttributionEvidencePanelProps) {
  const dataValidation = evidence.data_validation ?? [];
  const totalCount = evidence.rules.length + evidence.news.length + dataValidation.length;

  return (
    <section className="console-card rounded-lg p-5">
      <div className="mb-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xl font-semibold text-white">归因证据面板</h2>
          <span className="rounded-full border border-slate-600/70 bg-slate-900/70 px-3 py-1 text-xs font-semibold text-slate-200">
            证据 {totalCount} 条
          </span>
        </div>
        <p className="mt-2 text-sm leading-6 text-slate-400">
          新闻和规则仅作为归因证据，不直接改变风险概率；所有归因假设必须经过规则探索和历史校验后才可采纳。
        </p>
      </div>
      {totalCount ? (
        <div className="grid gap-3 xl:grid-cols-3">
          <div className="space-y-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">市场规则</p>
            {evidence.rules.slice(0, 4).map((rule) => (
              <RuleCard key={rule.rule_id} rule={rule} />
            ))}
            {!evidence.rules.length && <EmptyText text="暂无匹配市场规则证据。" />}
          </div>
          <div className="space-y-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">新闻依据</p>
            {evidence.news.slice(0, 4).map((news) => (
              <NewsCard key={news.news_id} news={news} />
            ))}
            {!evidence.news.length && <EmptyText text="暂无匹配新闻依据。" />}
          </div>
          <div className="space-y-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">数据验证</p>
            {dataValidation.slice(0, 4).map((item) => (
              <DataValidationCard key={item.evidence_id ?? item.source_record_id ?? item.source_title} item={item} />
            ))}
            {!dataValidation.length && <EmptyText text="数据验证证据会在生成归因上下文后自动注入。" />}
          </div>
        </div>
      ) : (
        <EmptyText text="当前没有匹配的市场规则、新闻事件或数据验证证据。" />
      )}
    </section>
  );
}

function EmptyText({ text }: { text: string }) {
  return (
    <div className="rounded-lg border border-slate-700/70 bg-slate-950/40 p-4 text-sm text-slate-400">
      {text}
    </div>
  );
}
