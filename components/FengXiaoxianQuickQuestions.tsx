"use client";

import type { FengXiaoxianPageContext } from "@/types";

const QUESTIONS: Record<FengXiaoxianPageContext, string[]> = {
  dashboard: ["今天风险分为什么高？", "哪些时段风险最高？", "最近14天风险趋势如何？"],
  risk_query: ["为什么系统给出这个方向判断？", "当前数据完整吗？", "这个方向判断可靠吗？"],
  harness: ["为什么推荐这条规则？", "哪些时点用了不同规则？", "自动探索比固定规则好吗？"],
  backtest: ["当前规则历史表现怎么样？", "这段收益为什么为负？", "最大亏损来自哪些时点？"],
  attribution: ["哪些假设还没有验证？", "哪些归因证据最强？", "下一轮应该验证什么？"],
  market_events: ["有没有新闻或规则事件需要关注？", "新闻是否影响新能源相关判断？", "哪些事件还未核验？"],
  reports: ["帮我总结这份报告。", "哪些时点建议申报？", "哪些地方需要谨慎？"]
};

export function FengXiaoxianQuickQuestions({
  pageContext,
  disabled,
  onAsk
}: {
  pageContext: FengXiaoxianPageContext;
  disabled?: boolean;
  onAsk: (question: string) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2">
      {QUESTIONS[pageContext].map((question) => (
        <button
          key={question}
          type="button"
          className="rounded-full border border-cyan-300/25 bg-cyan-300/10 px-3 py-1.5 text-left text-xs text-cyan-50 transition hover:border-cyan-200/50 hover:bg-cyan-300/20 disabled:cursor-not-allowed disabled:opacity-50"
          disabled={disabled}
          onClick={() => onAsk(question)}
        >
          {question}
        </button>
      ))}
    </div>
  );
}
