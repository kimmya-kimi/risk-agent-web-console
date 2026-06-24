from __future__ import annotations

import copy
from collections import Counter
from typing import Any


RISK_LEVELS = (
    (85, "极高"),
    (70, "高"),
    (40, "中"),
    (0, "低"),
)


def _as_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def _hour(timepoint: Any) -> int | None:
    try:
        return int(str(timepoint or "").split(":", 1)[0])
    except (TypeError, ValueError):
        return None


def risk_level(score: float | int | None) -> str:
    numeric = _as_float(score)
    if numeric is None:
        return "低"
    for threshold, label in RISK_LEVELS:
        if numeric >= threshold:
            return label
    return "低"


def _direction_text(item: dict[str, Any]) -> str:
    level = str(item.get("direction_level") or "")
    if level.endswith("正向"):
        return "正价差倾向"
    if level.endswith("负向"):
        return "负价差风险"
    return "中性观望"


def _missing_fields(item: dict[str, Any]) -> list[str]:
    diagnostics = item.get("diagnostics") or {}
    missing: list[str] = []
    if diagnostics.get("fallback_triggered") or diagnostics.get("fallback_reason"):
        missing.append("部分风险上下文")
    if diagnostics.get("target_bidding_space_mw") is None:
        missing.append("竞价空间")
    if diagnostics.get("target_new_energy_mw") is None:
        missing.append("新能源")
    return list(dict.fromkeys(missing))


def build_reason_tags(item: dict[str, Any], score: int | None = None) -> list[str]:
    diagnostics = item.get("diagnostics") or {}
    tags: list[str] = []
    sample_count = _as_int(item.get("sample_count"))
    prob_positive = _as_float(item.get("prob_positive"))
    prob_negative = _as_float(item.get("prob_negative"))
    diff = abs((prob_positive or 0.5) - (prob_negative or 0.5))
    hour = _hour(item.get("timepoint"))
    bidding_space = _as_float(diagnostics.get("target_bidding_space_mw"))
    new_energy = _as_float(diagnostics.get("target_new_energy_mw"))

    if sample_count < 20:
        tags.append("历史样本不足")
    if diff >= 0.30:
        tags.append("强信号")
    if hour is not None and 18 <= hour <= 21 and (score or 0) >= 70:
        tags.append("晚高峰风险")
    if hour is not None and 11 <= hour <= 14 and (new_energy is not None or (score or 0) >= 70):
        tags.append("午间波动")
    if bidding_space is not None and bidding_space < 0:
        tags.append("竞价空间收窄")
    if bidding_space is not None and bidding_space >= 8000:
        tags.append("竞价空间偏大")
    if str(item.get("confidence") or "") == "低" and sample_count >= 20:
        tags.append("规则表现不稳")
    if _missing_fields(item):
        tags.append("数据部分缺失")

    return list(dict.fromkeys(tags))[:5]


def build_risk_score(item: dict[str, Any]) -> int:
    diagnostics = item.get("diagnostics") or {}
    level = str(item.get("direction_level") or "")
    prob_positive = _as_float(item.get("prob_positive"))
    prob_negative = _as_float(item.get("prob_negative"))
    sample_count = _as_int(item.get("sample_count"))
    diff = abs((prob_positive or 0.5) - (prob_negative or 0.5))
    bidding_space = _as_float(diagnostics.get("target_bidding_space_mw"))

    if level in {"强正向", "强负向"}:
        direction_score = 45
    elif level in {"弱正向", "弱负向"}:
        direction_score = 30
    else:
        direction_score = 12
    direction_score += min(15, round(diff * 35))

    if sample_count <= 0:
        sample_score = 28
    elif sample_count < 10:
        sample_score = 24
    elif sample_count < 20:
        sample_score = 18
    elif sample_count < 30:
        sample_score = 10
    else:
        sample_score = 0

    boundary_score = 0
    if bidding_space is not None:
        if bidding_space < -5000:
            boundary_score += 18
        elif bidding_space < 0:
            boundary_score += 12
        elif bidding_space > 10000:
            boundary_score += 8

    uncertainty_score = 0
    if str(item.get("confidence") or "") == "低":
        uncertainty_score += 8
    if diagnostics.get("fallback_triggered") or diagnostics.get("fallback_reason"):
        uncertainty_score += 8

    data_quality_score = min(10, len(_missing_fields(item)) * 4)
    return max(0, min(100, int(round(direction_score + sample_score + boundary_score + uncertainty_score + data_quality_score))))


def enrich_timepoint(item: dict[str, Any]) -> dict[str, Any]:
    enriched = copy.deepcopy(item)
    score = build_risk_score(enriched)
    tags = build_reason_tags(enriched, score)
    enriched["risk_score"] = score
    enriched["risk_level"] = risk_level(score)
    enriched["direction"] = _direction_text(enriched)
    enriched["recommendation"] = enriched.get("action_suggestion") or "--"
    enriched["reason_tags"] = tags
    enriched["missing_fields"] = _missing_fields(enriched)
    return enriched


def _top_risk_slot(item: dict[str, Any], target_date: str) -> dict[str, Any]:
    diagnostics = item.get("diagnostics") or {}
    return {
        "date": target_date or item.get("target_date") or "",
        "timepoint": item.get("timepoint") or "",
        "risk_score": item.get("risk_score"),
        "risk_level": item.get("risk_level") or "--",
        "direction": item.get("direction") or _direction_text(item),
        "prob_positive": item.get("prob_positive"),
        "prob_negative": item.get("prob_negative"),
        "price": item.get("price") or item.get("dayahead_price"),
        "bidding_space": diagnostics.get("target_bidding_space_mw"),
        "renewable_forecast": diagnostics.get("target_new_energy_mw"),
        "renewable_actual": diagnostics.get("target_new_energy_actual_mw"),
        "renewable_deviation": diagnostics.get("target_new_energy_deviation_mw"),
        "load_forecast": diagnostics.get("target_load_mw"),
        "load_actual": diagnostics.get("target_load_actual_mw"),
        "load_deviation": diagnostics.get("target_load_deviation_mw"),
        "backtest_direction_accuracy": item.get("backtest_direction_accuracy"),
        "sample_count": item.get("sample_count"),
        "reason_tags": item.get("reason_tags") or [],
    }


def _overall(items: list[dict[str, Any]]) -> dict[str, Any]:
    if not items:
        return {
            "risk_score": None,
            "risk_level": "--",
            "high_risk_slots_count": 0,
            "recommended_slots": [],
            "overall_confidence": "待补充",
            "data_status": "待补充",
            "missing_fields": ["24时点结果"],
        }

    scores = [_as_int(item.get("risk_score")) for item in items]
    max_score = max(scores)
    avg_score = sum(scores) / len(scores)
    overall_score = int(round(max_score * 0.6 + avg_score * 0.4))
    high_risk = [item for item in items if _as_int(item.get("risk_score")) >= 70]
    recommended = [
        str(item.get("timepoint"))
        for item in sorted(items, key=lambda row: _as_int(row.get("risk_score")), reverse=True)
        if _as_int(item.get("risk_score")) >= 70 and item.get("timepoint")
    ][:6]

    low_confidence = [
        item for item in items if item.get("confidence") == "低" or _as_int(item.get("sample_count")) < 20
    ]
    low_ratio = len(low_confidence) / len(items)
    if low_ratio <= 0.2:
        overall_confidence = "中高"
    elif low_ratio <= 0.5:
        overall_confidence = "中"
    else:
        overall_confidence = "偏低"

    missing_counter = Counter(field for item in items for field in item.get("missing_fields", []))
    missing_fields = [field for field, _ in missing_counter.most_common(4)]
    data_status = "完整" if not missing_fields else "部分待补充"
    if len(missing_fields) >= 3 and len(high_risk) == 0:
        data_status = "待补充"

    return {
        "risk_score": overall_score,
        "risk_level": risk_level(overall_score),
        "high_risk_slots_count": len(high_risk),
        "recommended_slots": recommended,
        "overall_confidence": overall_confidence,
        "data_status": data_status,
        "missing_fields": missing_fields,
    }


def _slot_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    positive = [item for item in items if str(item.get("direction_level") or "").endswith("正向")]
    negative = [item for item in items if str(item.get("direction_level") or "").endswith("负向")]
    neutral = [item for item in items if item.get("direction_level") == "中性"]
    low = [
        item
        for item in items
        if item.get("confidence") == "低" or _as_int(item.get("sample_count")) < 20
    ]
    high_risk = sorted(
        [item for item in items if _as_int(item.get("risk_score")) >= 70],
        key=lambda row: _as_int(row.get("risk_score")),
        reverse=True,
    )
    return {
        "positive_slots_count": len(positive),
        "negative_slots_count": len(negative),
        "neutral_slots_count": len(neutral),
        "low_confidence_slots_count": len(low),
        "recommended_slots": [str(item.get("timepoint")) for item in high_risk if item.get("timepoint")][:8],
        "caution_slots": [
            str(item.get("timepoint"))
            for item in items
            if item.get("direction_level") in {"弱正向", "弱负向"} and item.get("timepoint")
        ][:8],
        "observe_slots": [
            str(item.get("timepoint"))
            for item in items
            if (
                item.get("direction_level") == "中性"
                or item.get("confidence") == "低"
                or _as_int(item.get("sample_count")) < 20
            )
            and item.get("timepoint")
        ][:10],
    }


def _data_quality(result: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    province = str(result.get("province") or "")
    present_slots = {str(item.get("timepoint")) for item in items if item.get("timepoint")}
    expected_slots = {f"{hour:02d}:00" for hour in range(24)} if len(items) > 1 else present_slots
    missing_slots = sorted(expected_slots - present_slots)
    warnings: list[str] = []
    mismatches: list[str] = []

    item_provinces = {str(item.get("province") or "") for item in items if item.get("province")}
    for item_province in sorted(item_provinces):
        if province and item_province and item_province != province:
            mismatches.append(f"风险结果省份为{item_province}，与选择省份{province}不一致")

    if missing_slots:
        warnings.append(f"缺少{len(missing_slots)}个时点结果")

    source_fields = {
        "weather_source_province": "气象",
        "bidding_space_source_province": "竞价空间",
        "renewable_source_province": "新能源",
        "load_source_province": "负荷",
    }
    sources = {
        "selected_province": province,
        "report_province": province,
        "weather_source_province": province if any((item.get("diagnostics") or {}).get("ens_weather_available") for item in items) else "",
        "bidding_space_source_province": province if any((item.get("diagnostics") or {}).get("target_bidding_space_mw") is not None for item in items) else "",
        "renewable_source_province": province if any((item.get("diagnostics") or {}).get("target_new_energy_mw") is not None for item in items) else "",
        "load_source_province": province if any((item.get("diagnostics") or {}).get("target_load_mw") is not None for item in items) else "",
    }
    for key, label in source_fields.items():
        source_province = sources.get(key) or ""
        if province and source_province and source_province != province:
            mismatches.append(f"{label}来源为{source_province}，与选择省份{province}不一致")

    status = "error" if mismatches else "warning" if warnings else "ok"
    return {
        **sources,
        "status": status,
        "slot_count": len(present_slots),
        "missing_slots": missing_slots,
        "warnings": warnings,
        "mismatches": mismatches,
    }


def _ranges(timepoints: list[str]) -> str:
    if not timepoints:
        return "暂无明显集中时段"
    return "、".join(timepoints[:8])


def build_daily_conclusion(items: list[dict[str, Any]], overall: dict[str, Any]) -> str:
    if not items:
        return "当前尚未形成可展示的24时点风险结果，请先运行价差风险评估。"
    positive = [item for item in items if str(item.get("direction_level") or "").endswith("正向")]
    negative = [item for item in items if str(item.get("direction_level") or "").endswith("负向")]
    neutral = [item for item in items if item.get("direction_level") == "中性"]
    low = [item for item in items if item.get("confidence") == "低" or _as_int(item.get("sample_count")) < 20]
    high_risk = sorted(items, key=lambda row: _as_int(row.get("risk_score")), reverse=True)
    top_slots = [str(item.get("timepoint")) for item in high_risk if _as_int(item.get("risk_score")) >= 70 and item.get("timepoint")]
    tag_counter = Counter(tag for item in items for tag in item.get("reason_tags", []))
    top_tags = [tag for tag, _ in tag_counter.most_common(4)]
    tag_text = "、".join(top_tags) if top_tags else "当前主要风险来源仍需结合边界条件继续复核"
    focus = _ranges(overall.get("recommended_slots") or top_slots)
    return (
        f"当日24个时点中，正价差倾向{len(positive)}个，负价差倾向{len(negative)}个，"
        f"中性或观望{len(neutral)}个，低可信或样本不足{len(low)}个。"
        f"高风险时段主要集中在{focus}，建议交易员重点关注这些时点的申报风险。"
        f"当前主要风险来源包括{tag_text}。"
        "以上为风险辅助分析，不直接替代人工交易决策。"
    )


def enrich_risk_response(response: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(response)
    items = [enrich_timepoint(item) for item in result.get("items") or []]
    target_date = str(result.get("target_date") or "")
    overall = _overall(items)
    top_slots = [_top_risk_slot(item, target_date) for item in sorted(items, key=lambda row: _as_int(row.get("risk_score")), reverse=True)[:10]]

    result["items"] = items
    result["slot_results"] = items
    result["overall"] = overall
    result["summary"] = _slot_summary(items)
    result["data_quality"] = _data_quality(result, items)
    result["top_risk_slots"] = top_slots
    result["daily_summary_14d"] = result.get("daily_summary_14d") or []
    result["daily_explanation"] = build_daily_conclusion(items, overall)
    return result
