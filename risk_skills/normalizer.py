from __future__ import annotations

from datetime import datetime
from typing import Any


ACTION_BY_LEVEL = {
    "强正向": "可偏积极",
    "弱正向": "谨慎积极",
    "中性": "观望",
    "弱负向": "谨慎保守",
    "强负向": "建议规避",
}


def clamp_probability(value: float | None) -> float:
    if value is None:
        return 0.5
    return round(max(0.0, min(1.0, float(value))), 4)


def build_direction_fields(prob_positive: float, prob_negative: float, sample_count: int) -> dict[str, Any]:
    prob_positive = clamp_probability(prob_positive)
    prob_negative = clamp_probability(prob_negative)
    diff = prob_positive - prob_negative
    abs_diff = abs(diff)

    if diff >= 0.30:
        direction_level = "强正向"
    elif 0.10 <= diff < 0.30:
        direction_level = "弱正向"
    elif -0.10 < diff < 0.10:
        direction_level = "中性"
    elif -0.30 < diff <= -0.10:
        direction_level = "弱负向"
    else:
        direction_level = "强负向"

    if sample_count >= 50 and abs_diff >= 0.30:
        confidence = "高"
    elif sample_count >= 30 and abs_diff >= 0.10:
        confidence = "中"
    else:
        confidence = "低"

    return {
        "direction_level": direction_level,
        "direction_advantage": round(abs_diff, 4),
        "confidence": confidence,
        "action_suggestion": ACTION_BY_LEVEL[direction_level],
    }


def build_sample_quality_comment(sample_count: int, confidence: str) -> str:
    if sample_count <= 0:
        return "真实 Risk Skill 已执行，但当前条件下未筛选到有效样本"
    if sample_count < 20:
        return "最终样本不足，建议仅作为弱参考信号"
    if confidence == "高":
        return "样本充足，方向概率可信度较高"
    if confidence == "中":
        return "样本数量中等，建议结合诊断信息确认"
    return "样本偏少或方向优势不强，建议谨慎参考"


def build_explain_text(item: dict[str, Any]) -> str:
    pct_pos = round(float(item.get("prob_positive") or 0.0) * 100)
    pct_neg = round(float(item.get("prob_negative") or 0.0) * 100)
    sample_count = int(item.get("sample_count") or 0)
    timepoint = item.get("timepoint", "-")
    level = item.get("direction_level", "中性")
    rule = item.get("rule_version", "")
    if sample_count <= 0:
        return (
            f"当前 {timepoint} 真实样本筛选后未获得有效价差样本，正负价差概率暂按 50%/50% 展示。"
            "建议交易员观望，并检查数据完整性或放宽筛选条件。"
        )
    return (
        f"当前 {timepoint} 正价差概率为 {pct_pos}%，负价差概率为 {pct_neg}%，"
        f"基于规则「{rule}」筛选出 {sample_count} 条历史相似样本，方向等级为{level}。"
        "该概率来自真实历史样本中 ΔP=日前价格-实时价格 的频率统计，前端未参与计算。"
    )


def normalize_timepoint_result(raw_item: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    positive_count = int(raw_item.get("positive_count") or 0)
    negative_count = int(raw_item.get("negative_count") or 0)
    valid_count = int(raw_item.get("valid_count") or positive_count + negative_count)
    sample_count = int(raw_item.get("sample_count") or valid_count)

    if valid_count > 0:
        prob_positive = clamp_probability(raw_item.get("prob_positive", positive_count / valid_count))
        prob_negative = clamp_probability(raw_item.get("prob_negative", negative_count / valid_count))
    else:
        prob_positive = 0.5
        prob_negative = 0.5

    fields = build_direction_fields(prob_positive, prob_negative, sample_count)
    rule_version = raw_item.get("rule_version") or params.get("rule_version") or "A 同月+节假日分开+竞价空间优先"
    diagnostics = dict(raw_item.get("diagnostics") or {})
    diagnostics.setdefault("initial_samples", int(raw_item.get("initial_samples") or 0))
    diagnostics.setdefault("same_hour_samples", int(raw_item.get("same_hour_samples") or 0))
    diagnostics.setdefault("date_range_filtered_samples", int(raw_item.get("date_range_filtered_samples") or 0))
    diagnostics.setdefault("holiday_filtered_samples", int(raw_item.get("holiday_filtered_samples") or 0))
    diagnostics.setdefault("bidding_space_filtered_samples", int(raw_item.get("bidding_space_filtered_samples") or 0))
    diagnostics.setdefault("renewable_filtered_samples", sample_count)
    diagnostics.setdefault("final_samples", sample_count)
    diagnostics.setdefault("positive_count", positive_count)
    diagnostics.setdefault("negative_count", negative_count)
    diagnostics.setdefault("neutral_count", int(raw_item.get("neutral_count") or 0))
    diagnostics.setdefault("valid_count", valid_count)
    diagnostics.setdefault("before_filter_count", diagnostics["initial_samples"])
    diagnostics.setdefault("base_sample_count", diagnostics["bidding_space_filtered_samples"])
    diagnostics.setdefault("renewable_filter_applied", bool(raw_item.get("renewable_filter_applied", False)))
    diagnostics.setdefault("after_renewable_sample_count", sample_count)
    diagnostics.setdefault("dropped_most_step", raw_item.get("dropped_most_step") or "")
    diagnostics.setdefault("fallback_triggered", bool(raw_item.get("fallback_triggered", False)))
    diagnostics.setdefault("fallback_reason", raw_item.get("fallback_reason") or "")
    diagnostics.setdefault("fallback_detail", raw_item.get("fallback_detail") or "")
    diagnostics.setdefault(
        "sample_quality_comment",
        build_sample_quality_comment(sample_count, fields["confidence"]),
    )
    diagnostics.setdefault("sample_window_mode", raw_item.get("sample_window_mode") or "online")
    diagnostics.setdefault("allowed_sample_months", raw_item.get("allowed_sample_months") or [])
    diagnostics.setdefault("actual_history_days_loaded", raw_item.get("actual_history_days_loaded"))
    diagnostics.setdefault("actual_sample_count_before_filter", raw_item.get("actual_sample_count_before_filter"))
    diagnostics.setdefault("used_full_history", bool(raw_item.get("used_full_history", False)))

    item = {
        "province": params.get("province") or raw_item.get("province") or "宁夏",
        "target_date": params.get("target_date") or raw_item.get("target_date"),
        "timepoint": raw_item.get("timepoint"),
        "prob_positive": prob_positive,
        "prob_negative": prob_negative,
        "probability_type": "historical_frequency",
        "sample_count": sample_count,
        "rule_version": rule_version,
        "fallback_triggered": diagnostics["fallback_triggered"],
        "diagnostics": diagnostics,
        **fields,
    }
    if isinstance(raw_item.get("spread_distribution"), dict):
        item["spread_distribution"] = raw_item["spread_distribution"]
    item["explain_text"] = raw_item.get("explain_text") or build_explain_text(item)
    return item


def normalize_risk_result(raw_result: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    items = [normalize_timepoint_result(item, params) for item in raw_result.get("items", [])]
    strong = [
        item["timepoint"]
        for item in items
        if item["direction_level"] in {"强正向", "强负向"} and item["sample_count"] > 0
    ]
    return {
        "request_id": raw_result.get("request_id") or f"risk-query-{datetime.now().strftime('%Y%m%d%H%M%S')}",
        "province": params.get("province") or raw_result.get("province") or "宁夏",
        "target_date": params.get("target_date") or raw_result.get("target_date"),
        "rule_version": raw_result.get("rule_version") or params.get("rule_version") or "auto",
        "selected_rule_version": raw_result.get("selected_rule_version")
        or raw_result.get("rule_version")
        or params.get("rule_version")
        or "A 同月+节假日分开+竞价空间优先",
        "daily_explanation": raw_result.get("daily_explanation")
        or (
            f"当前强方向信号主要集中在 {', '.join(strong[:6])}，建议交易员重点关注。"
            if strong
            else "当前查询未形成强方向信号，建议结合样本诊断谨慎判断。"
        ),
        "source": raw_result.get("source") or "real",
        "status": raw_result.get("status") or "done",
        "task_id": raw_result.get("task_id"),
        "fallback_reason": raw_result.get("fallback_reason") or "",
        "probability_type": "historical_frequency",
        "effective_sample_window": raw_result.get("effective_sample_window"),
        "actual_history_days_loaded": raw_result.get("actual_history_days_loaded"),
        "actual_sample_count_before_filter": raw_result.get("actual_sample_count_before_filter"),
        "used_full_history": bool(raw_result.get("used_full_history", False)),
        "fallback_detail": raw_result.get("fallback_detail") or "",
        "items": items,
        "logs": raw_result.get("logs", []),
    }
