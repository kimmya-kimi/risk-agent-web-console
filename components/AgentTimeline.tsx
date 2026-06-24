import type { AgentLog } from "@/types";

interface AgentTimelineProps {
  logs: AgentLog[];
}

function actorText(actor: string) {
  const mapping: Record<string, string> = {
    "Web Console": "网页控制台",
    "Risk Skill": "风险计算",
    "风险技能": "风险计算",
    Harness: "自动探索",
    Evaluator: "评估器",
    Selector: "规则选择器",
    "Report Service": "报告服务",
    "Risk Engine": "风险引擎",
    "Risk DB": "风险数据库"
  };
  return mapping[actor] ?? actor;
}

function messageText(message: string) {
  const replacements: Array<[RegExp, string]> = [
    [/candidate_generator started/g, "候选规则生成开始"],
    [/runner started/g, "规则运行开始"],
    [/evaluator started/g, "评估器开始打分"],
    [/selector started/g, "规则选择开始"],
    [/recommended_rule selected/g, "推荐规则已选择"],
    [/risk_query_skill/g, "风险查询"],
    [/risk_diagnostics_skill/g, "样本诊断"],
    [/风险查询技能/g, "风险查询"],
    [/风险诊断技能/g, "样本诊断"],
    [/evaluator/g, "评估器"],
    [/selector/g, "规则选择器"],
    [/best rule/g, "最优规则"]
  ];
  return replacements.reduce((current, [pattern, replacement]) => current.replace(pattern, replacement), message)
    .replace(/rule ([A-Z]\d*) running/g, "规则 $1 运行中");
}

export function AgentTimeline({ logs }: AgentTimelineProps) {
  return (
    <section className="console-card rounded-lg p-4">
      <div className="mb-4">
        <h2 className="text-lg font-semibold text-white">智能体操作日志</h2>
        <p className="mt-1 text-sm text-slate-400">展示网页控制台背后的风险计算与规则探索过程</p>
      </div>
      <div className="space-y-3">
        {logs.map((log, index) => (
          <div key={log.id} className="grid grid-cols-[72px_1fr] gap-3">
            <div className="text-xs text-slate-400">{log.timestamp}</div>
            <div className="relative border-l border-line pb-3 pl-4">
              <span className={`absolute -left-[5px] top-1 h-2.5 w-2.5 rounded-full ${
                log.status === "running" ? "bg-cyan-300" : "bg-emerald-300"
              }`} />
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded border border-line bg-slate-950 px-2 py-0.5 text-xs text-cyan-100">
                  {actorText(log.actor)}
                </span>
                <span className="text-sm text-slate-100">{messageText(log.message)}</span>
              </div>
              {index === logs.length - 1 && <div className="mt-2 text-xs text-slate-500">链路完成，等待下一次任务</div>}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
