import type { DirectionLevel, RiskDailyResponse, RiskTimepoint } from "@/types";

const levels: DirectionLevel[] = [
  "弱负向",
  "中性",
  "弱正向",
  "强正向",
  "弱正向",
  "中性",
  "弱负向",
  "强负向"
];

const suggestions: Record<DirectionLevel, string> = {
  强正向: "可偏积极",
  弱正向: "小幅偏积极",
  中性: "保持观望",
  弱负向: "小幅偏谨慎",
  强负向: "建议规避"
};

function buildDiagnostics(index: number, finalSamples: number, fallback: boolean) {
  const initial = 1180 + index * 6;
  const sameHour = 160 + (index % 7) * 8;
  const dateRange = 84 + (index % 6) * 7;
  const holiday = Math.max(finalSamples + 8, dateRange - 18 - (index % 4) * 4);
  const bidding = Math.max(finalSamples, holiday - 10 - (index % 5) * 3);

  return {
    initial_samples: initial,
    same_hour_samples: sameHour,
    date_range_filtered_samples: dateRange,
    holiday_filtered_samples: holiday,
    bidding_space_filtered_samples: bidding,
    renewable_filtered_samples: finalSamples,
    final_samples: finalSamples,
    dropped_most_step: "同小时筛选",
    fallback_triggered: fallback,
    fallback_reason: fallback ? "基础筛选后样本不足，放宽竞价空间匹配区间" : "",
    sample_quality_comment:
      finalSamples < 20
        ? "最终样本不足，建议仅作为弱参考信号"
        : finalSamples < 45
          ? "样本数量中等，建议结合诊断信息确认"
          : "样本充足，方向概率可信度较高"
  };
}

const timepoints: RiskTimepoint[] = Array.from({ length: 24 }, (_, index) => {
  const hour = `${String(index).padStart(2, "0")}:00` as `${string}:00`;
  const level = levels[(index + 1) % levels.length];
  const strongPositiveHours = [10, 14, 18];
  const strongNegativeHours = [7, 21];
  const basePositive = strongPositiveHours.includes(index)
    ? 0.76
    : strongNegativeHours.includes(index)
      ? 0.27
      : 0.44 + ((index * 7) % 19) / 100;
  const prob_positive = Number(Math.min(0.82, Math.max(0.18, basePositive)).toFixed(2));
  const prob_negative = Number((1 - prob_positive).toFixed(2));
  const direction_level: DirectionLevel =
    prob_positive >= 0.7
      ? "强正向"
      : prob_positive >= 0.56
        ? "弱正向"
        : prob_positive <= 0.3
          ? "强负向"
          : prob_positive <= 0.44
            ? "弱负向"
            : "中性";
  const sample_count = index === 3 ? 16 : 34 + ((index * 11) % 43);
  const confidence = sample_count < 20 ? "低" : sample_count < 45 ? "中" : "高";
  const fallback_triggered = sample_count < 22;
  const diagnostics = buildDiagnostics(index, sample_count, fallback_triggered);

  return {
    province: "宁夏",
    target_date: "2026-04-28",
    timepoint: hour,
    prob_positive,
    prob_negative,
    direction_level,
    direction_advantage: Number(Math.abs(prob_positive - prob_negative).toFixed(2)),
    sample_count,
    confidence,
    action_suggestion: suggestions[direction_level],
    rule_version: "A 同月+节假日分开+竞价空间优先",
    fallback_triggered,
    explain_text:
      hour === "14:00"
        ? "当前 14:00 正价差概率为 76%，主要由于相似历史样本中竞价空间处于同区间时，正价差出现频率较高；最终样本数为 62，可信度较高。建议该时段可偏积极，但仍需关注新能源预测偏差。"
        : `当前 ${hour} 正价差概率为 ${Math.round(prob_positive * 100)}%，样本筛选后保留 ${sample_count} 条历史相似样本，方向等级为${direction_level}。建议按该时点信号强度执行${suggestions[direction_level]}策略。`,
    diagnostics
  };
});

export const riskDailyMock: RiskDailyResponse = {
  request_id: "risk-query-20260428-nx-full-day",
  province: "宁夏",
  target_date: "2026-04-28",
  selected_rule_version: "A 同月+节假日分开+竞价空间优先",
  daily_explanation:
    "当前日内强方向信号主要集中在 10:00、14:00、18:00，建议交易员重点关注。",
  items: timepoints
};
