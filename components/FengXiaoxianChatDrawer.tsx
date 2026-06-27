"use client";

import { FormEvent, useState } from "react";
import { Minus, Send, X } from "lucide-react";

import { FengXiaoxianAvatar } from "@/components/FengXiaoxianAvatar";
import { FengXiaoxianChartResult } from "@/components/FengXiaoxianChartResult";
import { FengXiaoxianEvidencePanel } from "@/components/FengXiaoxianEvidencePanel";
import { FengXiaoxianQuickQuestions } from "@/components/FengXiaoxianQuickQuestions";
import type { FengXiaoxianChatResponse, FengXiaoxianPageContext, FengXiaoxianState } from "@/types";

export type FengXiaoxianMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  response?: FengXiaoxianChatResponse;
};

const PAGE_LABELS: Record<FengXiaoxianPageContext, string> = {
  dashboard: "总览",
  risk_query: "风险查询",
  harness: "自动探索",
  backtest: "收益回测",
  attribution: "归因实验",
  market_events: "市场事件",
  reports: "报告中心"
};

const STATUS_COPY: Record<FengXiaoxianState, string> = {
  idle: "我在，随时帮你看风险",
  thinking: "正在理解你的问题",
  querying: "正在查询业务数据",
  analyzing: "正在分析结果",
  warning: "发现需要谨慎关注的信息",
  done: "分析完成"
};

function confidenceLabel(value?: string) {
  if (value === "high") return "高可信";
  if (value === "medium") return "中可信";
  if (value === "low") return "低可信";
  return "可信度待评估";
}

function sourceLabel(response?: FengXiaoxianChatResponse) {
  if (response?.source === "llm") return "已基于当前系统结果智能整理";
  if (response?.llm_called && response?.source === "template") return "已使用基础回答";
  if (response?.tool_status === "partial") return "基于当前已接入数据生成";
  if (response?.source === "template" && response.llm_fallback_reason) return "当前为基础规则回答";
  return "基于当前系统结果生成";
}

type PlanStep = NonNullable<NonNullable<FengXiaoxianChatResponse["analysis_plan"]>["steps"]>[number];

function planStepText(step: PlanStep) {
  if (typeof step === "string") {
    return step;
  }
  if (!step || typeof step !== "object") {
    return "";
  }
  const tool = typeof step.tool === "string" ? step.tool : "";
  const reason = typeof step.reason === "string" ? step.reason : "";
  const status = typeof step.status === "string" ? step.status : "";
  return [tool, reason, status].filter(Boolean).join(" · ") || JSON.stringify(step);
}

export function FengXiaoxianChatDrawer({
  open,
  state,
  pageContext,
  province,
  date,
  timepoint,
  messages,
  onClose,
  onMinimize,
  onAsk
}: {
  open: boolean;
  state: FengXiaoxianState;
  pageContext: FengXiaoxianPageContext;
  province: string;
  date: string;
  timepoint: string;
  messages: FengXiaoxianMessage[];
  onClose: () => void;
  onMinimize: () => void;
  onAsk: (question: string) => void;
}) {
  const [input, setInput] = useState("");
  if (!open) {
    return null;
  }
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const text = input.trim();
    if (!text) {
      return;
    }
    setInput("");
    onAsk(text);
  };
  return (
    <section className="fixed bottom-24 right-5 z-50 flex max-h-[calc(100vh-7rem)] w-[min(430px,calc(100vw-2rem))] flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xl shadow-slate-900/15">
      <header className="border-b border-slate-200 bg-slate-50 px-4 py-3">
        <div className="flex items-center gap-3">
          <FengXiaoxianAvatar state={state} size="medium" />
          <div className="min-w-0 flex-1">
            <div className="text-base font-semibold text-slate-950">问问风小险</div>
            <div className="text-xs text-slate-500">电力交易风险助手</div>
            <div className="mt-1 flex items-center gap-2 text-xs text-sky-700">
              <span className="h-1.5 w-1.5 rounded-full bg-sky-500 shadow-[0_0_10px_rgba(14,165,233,0.55)]" />
              {STATUS_COPY[state]}
            </div>
          </div>
          <button className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-950" onClick={onMinimize} aria-label="最小化">
            <Minus size={16} />
          </button>
          <button className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-950" onClick={onClose} aria-label="关闭">
            <X size={16} />
          </button>
        </div>
        <div className="mt-3 rounded-md border border-slate-200 bg-white px-3 py-2 text-xs leading-5 text-slate-600">
          当前上下文：{PAGE_LABELS[pageContext]} · {province} · {date} · {timepoint === "all" ? "全日" : timepoint}
        </div>
      </header>

      <div className="flex-1 overflow-auto px-4 py-3">
        <FengXiaoxianQuickQuestions pageContext={pageContext} disabled={state !== "idle" && state !== "done" && state !== "warning"} onAsk={onAsk} />
        <div className="mt-4 space-y-3">
          {messages.length === 0 ? (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm leading-6 text-slate-600">
              你可以问我：今天哪些时点风险最高？为什么 18:00 负价差风险高？当前规则历史表现怎么样？我的回答只基于系统已有结果和证据。
            </div>
          ) : null}
          {messages.map((message) => (
            <div key={message.id} className={message.role === "user" ? "flex justify-end" : "flex justify-start"}>
              <div
                className={
                  message.role === "user"
                    ? "max-w-[86%] rounded-lg bg-sky-600 px-3 py-2 text-sm leading-6 text-white"
                    : "max-w-[92%] rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm leading-6 text-slate-800 shadow-sm"
                }
              >
                <div className="whitespace-pre-wrap">{message.content}</div>
                {message.response ? (
                  <>
                    <div className="mt-3 flex flex-wrap gap-2 text-[11px]">
                      <span className="rounded-full border border-sky-200 bg-sky-50 px-2 py-1 text-sky-700">
                        {sourceLabel(message.response)}
                      </span>
                      <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-1 text-slate-600">
                        {confidenceLabel(message.response.confidence)}
                      </span>
                      {message.response.memory_used ? (
                        <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2 py-1 text-emerald-700">
                          已参考本轮上下文
                        </span>
                      ) : null}
                    </div>
                    <FengXiaoxianEvidencePanel evidence={message.response.evidence} />
                    <FengXiaoxianChartResult chart={message.response.chart_result} table={message.response.table} />
                    {message.response.analysis_plan ? (
                      <details className="mt-3 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
                        <summary className="cursor-pointer font-medium text-slate-700">分析计划</summary>
                        <div className="mt-2 space-y-2">
                          <div className="font-medium text-slate-800">{message.response.analysis_plan.title}</div>
                          {message.response.analysis_plan.steps?.length ? (
                            <ol className="list-decimal space-y-1 pl-4">
                              {message.response.analysis_plan.steps.slice(0, 6).map((step, index) => (
                                <li key={`${index}-${planStepText(step)}`}>{planStepText(step)}</li>
                              ))}
                            </ol>
                          ) : null}
                          {message.response.analysis_plan.evidence_needed?.length ? (
                            <div className="text-slate-500">
                              需要证据：{message.response.analysis_plan.evidence_needed.slice(0, 6).join("、")}
                            </div>
                          ) : null}
                        </div>
                      </details>
                    ) : null}
                    {message.response.warning ? (
                      <div className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                        {message.response.warning}
                      </div>
                    ) : null}
                  </>
                ) : null}
              </div>
            </div>
          ))}
          {state !== "idle" && state !== "done" && state !== "warning" ? (
            <div className="flex justify-start">
              <div className="rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-sky-700">
                {STATUS_COPY[state]}...
              </div>
            </div>
          ) : null}
        </div>
      </div>

      <form onSubmit={submit} className="border-t border-slate-200 p-3">
        <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
          <input
            value={input}
            onChange={(event) => setInput(event.target.value)}
            className="min-w-0 flex-1 bg-transparent text-sm text-slate-950 outline-none placeholder:text-slate-400"
            placeholder="输入问题，例如：今天哪些时点需要重点关注？"
          />
          <button
            type="submit"
            disabled={!input.trim() || (state !== "idle" && state !== "done" && state !== "warning")}
            className="rounded-md bg-sky-600 p-2 text-white hover:bg-sky-500 disabled:cursor-not-allowed disabled:opacity-50"
            aria-label="发送"
          >
            <Send size={16} />
          </button>
        </div>
      </form>
    </section>
  );
}
