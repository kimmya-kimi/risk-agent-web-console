import type { HarnessResultResponse } from "@/types";

export const harnessResultsMock: HarnessResultResponse = {
  task_id: "harness-20260428-nx",
  status: "succeeded",
  recommended_rule_id: "A",
  recommended_reason:
    "当前推荐 A 规则：同月+节假日分开+竞价空间优先。原因是该规则强信号命中率最高，样本覆盖率满足要求，且概率分桶趋势较好。",
  results: [
    {
      rule_id: "A",
      rule_name: "同月+节假日分开+竞价空间优先",
      total_accuracy: 0.64,
      strong_signal_accuracy: 0.71,
      sample_coverage: 0.86,
      insufficient_sample_rate: 0.12,
      calibration_status: "基本单调",
      score: 91.5,
      recommend_status: "推荐"
    },
    {
      rule_id: "B",
      rule_name: "同季+竞价空间优先",
      total_accuracy: 0.61,
      strong_signal_accuracy: 0.66,
      sample_coverage: 0.91,
      insufficient_sample_rate: 0.08,
      calibration_status: "局部波动",
      score: 84.2,
      recommend_status: "候选"
    },
    {
      rule_id: "C",
      rule_name: "近90天+竞价空间",
      total_accuracy: 0.58,
      strong_signal_accuracy: 0.63,
      sample_coverage: 0.74,
      insufficient_sample_rate: 0.19,
      calibration_status: "趋势偏弱",
      score: 76.8,
      recommend_status: "候选"
    },
    {
      rule_id: "D",
      rule_name: "同月+新能源优先",
      total_accuracy: 0.6,
      strong_signal_accuracy: 0.64,
      sample_coverage: 0.69,
      insufficient_sample_rate: 0.23,
      calibration_status: "样本不足",
      score: 72.4,
      recommend_status: "不推荐"
    },
    {
      rule_id: "E1",
      rule_name: "近90天+ENS气象相似-严格",
      total_accuracy: 0.62,
      strong_signal_accuracy: 0.68,
      sample_coverage: 0.72,
      insufficient_sample_rate: 0.2,
      calibration_status: "等待真实运行",
      score: 80.1,
      recommend_status: "候选"
    },
    {
      rule_id: "E2",
      rule_name: "近90天+ENS气象相似-中等",
      total_accuracy: 0.63,
      strong_signal_accuracy: 0.67,
      sample_coverage: 0.8,
      insufficient_sample_rate: 0.15,
      calibration_status: "等待真实运行",
      score: 82.4,
      recommend_status: "候选"
    },
    {
      rule_id: "E3",
      rule_name: "近90天+ENS气象相似-宽松",
      total_accuracy: 0.6,
      strong_signal_accuracy: 0.64,
      sample_coverage: 0.88,
      insufficient_sample_rate: 0.1,
      calibration_status: "等待真实运行",
      score: 79.2,
      recommend_status: "候选"
    }
  ],
  timepoint_recommendations: []
};
