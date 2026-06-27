"use client";

import { useMemo, useState } from "react";
import { MessageCircle } from "lucide-react";

import { chatWithFengXiaoxian } from "@/lib/api";
import { FengXiaoxianAvatar } from "@/components/FengXiaoxianAvatar";
import { FengXiaoxianChatDrawer, type FengXiaoxianMessage } from "@/components/FengXiaoxianChatDrawer";
import type { FengXiaoxianPageContext, FengXiaoxianState } from "@/types";

function toPageContext(page: string): FengXiaoxianPageContext {
  if (page === "risk-query") return "risk_query";
  if (page === "market-events") return "market_events";
  if (page === "harness") return "harness";
  if (page === "backtest") return "backtest";
  if (page === "attribution") return "attribution";
  if (page === "reports") return "reports";
  return "dashboard";
}

function toApiTimepoint(timepoint: string) {
  return timepoint === "全日" ? "all" : timepoint;
}

function stateForQuestion(question: string): FengXiaoxianState {
  if (/回测|收益|归因|原因|相关性|热力图|趋势图/.test(question)) {
    return "analyzing";
  }
  if (/价格|竞价空间|负荷|新能源|联络线|气象|风速|降水|短波/.test(question)) {
    return "querying";
  }
  return "thinking";
}

export function FengXiaoxianWidget({
  page,
  province,
  date,
  timepoint
}: {
  page: string;
  province: string;
  date: string;
  timepoint: string;
}) {
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<FengXiaoxianState>("idle");
  const [messages, setMessages] = useState<FengXiaoxianMessage[]>([]);
  const [sessionId, setSessionId] = useState(() => {
    if (typeof window === "undefined") {
      return `fx-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    }
    const existing = window.sessionStorage.getItem("fengxiaoxian_session_id");
    if (existing) {
      return existing;
    }
    const next = `fx-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    window.sessionStorage.setItem("fengxiaoxian_session_id", next);
    return next;
  });
  const pageContext = useMemo(() => toPageContext(page), [page]);

  const ask = async (question: string) => {
    const userMessage: FengXiaoxianMessage = {
      id: `user-${Date.now()}`,
      role: "user",
      content: question
    };
    setMessages((current) => [...current, userMessage]);
    setState(stateForQuestion(question));
    try {
      const response = await chatWithFengXiaoxian({
        question,
        province,
        date,
        timepoint: toApiTimepoint(timepoint),
        page_context: pageContext,
        session_id: sessionId
      });
      if (response.session_id && response.session_id !== sessionId) {
        setSessionId(response.session_id);
        if (typeof window !== "undefined") {
          window.sessionStorage.setItem("fengxiaoxian_session_id", response.session_id);
        }
      }
      setMessages((current) => [
        ...current,
        {
          id: `assistant-${Date.now()}`,
          role: "assistant",
          content: response.answer,
          response
        }
      ]);
      setState(response.confidence === "low" ? "warning" : "done");
    } catch (error) {
      const message = error instanceof Error ? error.message : "助手请求失败";
      setMessages((current) => [
        ...current,
        {
          id: `assistant-error-${Date.now()}`,
          role: "assistant",
          content: `当前未能完成查询：${message}`
        }
      ]);
      setState("warning");
    }
  };

  return (
    <>
      <button
        type="button"
        className="group fixed bottom-6 right-5 z-50 flex items-center gap-3 rounded-full border border-slate-200 bg-white px-4 py-3 text-sm font-semibold text-slate-800 shadow-2xl shadow-slate-900/15 transition hover:-translate-y-0.5 hover:border-sky-200 hover:shadow-sky-200/50"
        onClick={() => setOpen(true)}
        aria-label="问问风小险"
      >
        <span className="pointer-events-none absolute inset-0 rounded-full border border-sky-200 opacity-0 transition duration-300 group-hover:scale-125 group-hover:opacity-100" />
        <span className="pointer-events-none absolute -top-10 right-2 whitespace-nowrap rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700 opacity-0 shadow-lg shadow-slate-900/10 transition duration-200 group-hover:-translate-y-1 group-hover:opacity-100">
          问问风小险
        </span>
        <FengXiaoxianAvatar state={state} size="small" />
        <span className="hidden sm:inline">问问风小险</span>
        <MessageCircle size={18} className="sm:hidden" />
      </button>
      <FengXiaoxianChatDrawer
        open={open}
        state={state}
        pageContext={pageContext}
        province={province}
        date={date}
        timepoint={toApiTimepoint(timepoint)}
        messages={messages}
        onClose={() => setOpen(false)}
        onMinimize={() => setOpen(false)}
        onAsk={ask}
      />
    </>
  );
}
