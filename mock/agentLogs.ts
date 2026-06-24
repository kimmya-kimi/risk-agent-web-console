import type { AgentLog } from "@/types";

export const agentLogsMock: AgentLog[] = [
  {
    id: "log-1",
    timestamp: "15:31:02",
    actor: "网页控制台",
    message: "接收查询任务：宁夏 2026-04-28 全日",
    status: "done"
  },
  {
    id: "log-2",
    timestamp: "15:31:03",
    actor: "风险技能",
    message: "调用风险查询技能",
    status: "done"
  },
  {
    id: "log-3",
    timestamp: "15:31:04",
    actor: "自动探索",
    message: "生成候选规则 A/B/C/D/E1/E2/E3",
    status: "done"
  },
  {
    id: "log-4",
    timestamp: "15:31:05",
    actor: "风险技能",
    message: "调用风险诊断技能",
    status: "done"
  },
  {
    id: "log-5",
    timestamp: "15:31:06",
    actor: "评估器",
    message: "执行评估器评分",
    status: "done"
  },
  {
    id: "log-6",
    timestamp: "15:31:07",
    actor: "规则选择器",
    message: "选择当前最优规则",
    status: "done"
  },
  {
    id: "log-7",
    timestamp: "15:31:08",
    actor: "风险技能",
    message: "生成交易建议与解释文本",
    status: "done"
  }
];
