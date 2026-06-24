import type { BacktestSummaryResponse } from "@/types";

export const backtestSummaryMock: BacktestSummaryResponse = {
  backtest_period: "2025-10-01 至 2026-03-31",
  acceptance_status: "通过",
  metrics: [
    {
      key: "total_direction_accuracy",
      label: "总方向命中率",
      value: "64%",
      threshold: ">= 60%",
      passed: true
    },
    {
      key: "strong_signal_accuracy",
      label: "强信号命中率",
      value: "71%",
      threshold: ">= 65%",
      passed: true
    },
    {
      key: "insufficient_sample_rate",
      label: "样本不足占比",
      value: "12%",
      threshold: "<= 20%",
      passed: true
    },
    {
      key: "calibration_trend",
      label: "概率分桶趋势",
      value: "基本单调",
      threshold: "基本单调",
      passed: true
    },
    {
      key: "candidate_rule_count",
      label: "候选规则自动对比",
      value: "7 套",
      threshold: ">= 4 套",
      passed: true
    }
  ]
};
