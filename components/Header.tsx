import { Activity, Bot } from "lucide-react";

export function Header() {
  return (
    <header className="flex flex-col gap-4 border-b border-line pb-6 lg:flex-row lg:items-end lg:justify-between">
      <div>
        <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-sky-200 bg-sky-50 px-3 py-1 text-xs font-medium text-sky-700">
          <Bot size={14} />
          交易风控台
        </div>
        <h1 className="max-w-5xl text-2xl font-semibold tracking-normal text-slate-950 lg:text-4xl">
          交易风控台
        </h1>
        <p className="mt-3 text-sm text-slate-600 lg:text-base">
          电力交易风险量化与智能决策控制台
        </p>
      </div>
      <div className="flex items-center gap-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
        <Activity size={18} />
        <span>风险计算服务已就绪</span>
      </div>
    </header>
  );
}
