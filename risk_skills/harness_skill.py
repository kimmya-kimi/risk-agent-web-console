from __future__ import annotations

import uuid
import time
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from .ens_weather_feature import get_last_table as get_ens_weather_last_table
from .ens_weather_feature import load_ens_weather_features
from . import province_router
from .risk_query_skill import (
    actual_directions_for_date,
    all_day_hours,
    display_timepoint,
    normalize_date,
    normalize_hour,
    query_risk,
)
from .normalizer import build_direction_fields, build_sample_quality_comment


class MissingActualDirectionError(RuntimeError):
    pass


HEAVY_HARNESS_PROVINCES = {"甘肃", "甘肃省", "河北南网", "河北", "河北省", "冀南"}
HEAVY_HARNESS_CANDIDATES = ("A", "B", "C", "D")
HEAVY_FULL_DAY_BACKTEST_DAYS = 1
HEAVY_SINGLE_BACKTEST_DAYS = 2
_LAST_LOGS: list[dict[str, str]] = []

CONTINUATION_FEATURE_LABELS = {
    "yesterday_same_hour_spread_sign": "昨日同小时价差方向",
    "last_3_days_same_hour_positive_ratio": "近3日同小时正价差占比",
    "last_7_days_same_hour_positive_ratio": "近7日同小时正价差占比",
    "spread_sign_streak": "同小时价差方向连续性",
    "spread_momentum": "同小时价差动量",
}

AUTO_FEATURE_ALIASES = {
    "ratio3": "last_3_days_same_hour_positive_ratio",
    "ratio7": "last_7_days_same_hour_positive_ratio",
    "streak": "spread_sign_streak",
}


def _log(actor: str, message: str, status: str = "done") -> dict[str, str]:
    item = {
        "id": f"log-{uuid.uuid4().hex[:10]}",
        "timestamp": datetime.now().strftime("%H:%M:%S"),
        "actor": actor,
        "message": message,
        "status": status,
    }
    _LAST_LOGS.append(item)
    return item


def get_last_logs() -> list[dict[str, str]]:
    return list(_LAST_LOGS)


def _reset_logs() -> None:
    _LAST_LOGS.clear()


def _rule_from_id(rule_id: str, rules: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return rules.get(str(rule_id).strip().upper(), rules["A"])


def _is_heavy_harness_province(province: Any) -> bool:
    return str(province or "").strip() in HEAVY_HARNESS_PROVINCES


def _backtest_dates(target_date: str, window: str, max_days: int | None = None) -> list[str]:
    target = pd.Timestamp(target_date).date()
    days = 7 if window in {"recent_7_days", "recent_14_days", "", None} else 7
    if max_days is not None:
        days = min(days, int(max_days))
    out = []
    for offset in range(days, 0, -1):
        out.append((target - timedelta(days=offset)).strftime("%Y-%m-%d"))
    return out


def _is_all_day_timepoint(value: Any) -> bool:
    return str(value or "").strip().lower() in {"all", "全日"}


def _timepoint_sequence() -> list[str]:
    return [display_timepoint(hour) for hour in all_day_hours()]


def _compact_candidate_ids(province: str, candidate_ids: list[str], province_rules: dict[str, dict[str, Any]]) -> list[str]:
    normalized: list[str] = []
    for rule_id in candidate_ids:
        if rule_id in province_rules and rule_id not in normalized:
            normalized.append(rule_id)
    if not _is_heavy_harness_province(province):
        return normalized

    compact = [rule_id for rule_id in HEAVY_HARNESS_CANDIDATES if rule_id in normalized and rule_id in province_rules]
    if not compact:
        compact = normalized[:5]
    dropped = [rule_id for rule_id in normalized if rule_id not in compact]
    if dropped:
        _log(
            "candidate_generator",
            f"{province} Harness fast mode：候选规则压缩为 {','.join(compact)}，跳过 {','.join(dropped)} 以避免长时间阻塞",
            "pending",
        )
    return compact


def _predict_direction(item: dict[str, Any]) -> str:
    if not item or int(item.get("sample_count") or 0) <= 0:
        return "insufficient"
    pos = float(item.get("prob_positive") or 0.0)
    neg = float(item.get("prob_negative") or 0.0)
    if pos > neg:
        return "positive"
    if neg > pos:
        return "negative"
    return "neutral"


def _empty_record(rule: dict[str, Any], day: str, timepoint: str, error: str = "") -> dict[str, Any]:
    return {
        "rule_id": rule["rule_id"],
        "backtest_date": day,
        "timepoint": timepoint,
        "prob_positive": None,
        "prob_negative": None,
        "sample_count": 0,
        "predicted_direction": "insufficient",
        "actual_direction": "unknown",
        "is_strong_signal": False,
        "is_correct": False,
        "is_insufficient": True,
        "error": error,
    }


def _record_from_item(
    rule: dict[str, Any],
    day: str,
    item: dict[str, Any],
    actual: dict[str, Any] | None,
) -> dict[str, Any]:
    predicted = _predict_direction(item)
    prob_positive = float(item.get("prob_positive") or 0.0)
    prob_negative = float(item.get("prob_negative") or 0.0)
    sample_count = int(item.get("sample_count") or 0)
    actual_direction_value = (actual or {}).get("actual_direction") or "unknown"
    is_insufficient = predicted == "insufficient"
    is_strong = abs(prob_positive - prob_negative) >= 0.30 and sample_count > 0
    is_correct = predicted == actual_direction_value and predicted in {"positive", "negative"}
    return {
        "rule_id": rule["rule_id"],
        "backtest_date": day,
        "timepoint": item.get("timepoint") or "",
        "prob_positive": prob_positive,
        "prob_negative": prob_negative,
        "sample_count": sample_count,
        "predicted_direction": predicted,
        "actual_direction": actual_direction_value,
        "is_strong_signal": bool(is_strong),
        "is_correct": bool(is_correct),
        "is_insufficient": bool(is_insufficient),
        "dayahead_price": (actual or {}).get("dayahead_price"),
        "realtime_price": (actual or {}).get("realtime_price"),
        "spread": (actual or {}).get("spread"),
        "error": "" if actual else "缺少该时点真实日前/实时价格",
    }


def _sign_from_spread(spread: Any) -> int:
    try:
        value = float(spread)
    except (TypeError, ValueError):
        return 0
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0


def _date_offset(day: str, offset: int) -> str:
    return (pd.Timestamp(day) - pd.Timedelta(days=offset)).strftime("%Y-%m-%d")


def _preload_actuals_for_explorer(
    province: str,
    target_date: str,
    backtest_dates: list[str],
) -> dict[str, dict[str, dict[str, Any]]]:
    if not backtest_dates:
        return {}
    start = pd.Timestamp(backtest_dates[0]) - pd.Timedelta(days=7)
    end = pd.Timestamp(target_date) - pd.Timedelta(days=1)
    days = pd.date_range(start, end).strftime("%Y-%m-%d").tolist()
    actuals_by_day: dict[str, dict[str, dict[str, Any]]] = {}
    for day in days:
        try:
            actuals_by_day[day] = actual_directions_for_date(day, province)
        except Exception as exc:  # noqa: BLE001
            actuals_by_day[day] = {}
            _log("runner", f"{day} 实际日前/实时价差读取失败：{type(exc).__name__}: {exc}", "pending")
    return actuals_by_day


def _spread_history_features(
    actuals_by_day: dict[str, dict[str, dict[str, Any]]],
    day: str,
    timepoint: str,
) -> dict[str, Any]:
    spreads: list[float | None] = []
    for offset in range(1, 8):
        actual = actuals_by_day.get(_date_offset(day, offset), {}).get(timepoint)
        spread = actual.get("spread") if actual else None
        try:
            spreads.append(float(spread))
        except (TypeError, ValueError):
            spreads.append(None)

    valid_3 = [value for value in spreads[:3] if value is not None and value != 0]
    valid_7 = [value for value in spreads if value is not None and value != 0]
    yesterday_spread = spreads[0]
    yesterday_sign = _sign_from_spread(yesterday_spread)

    streak = 0
    if yesterday_sign:
        for spread in spreads:
            sign = _sign_from_spread(spread)
            if sign == yesterday_sign:
                streak += sign
            else:
                break

    previous_3 = [value for value in spreads[1:4] if value is not None]
    spread_momentum = None
    if yesterday_spread is not None and previous_3:
        spread_momentum = float(yesterday_spread) - sum(previous_3) / len(previous_3)

    return {
        "yesterday_same_hour_spread_sign": yesterday_sign,
        "last_3_days_same_hour_positive_ratio": None if not valid_3 else sum(1 for value in valid_3 if value > 0) / len(valid_3),
        "last_7_days_same_hour_positive_ratio": None if not valid_7 else sum(1 for value in valid_7 if value > 0) / len(valid_7),
        "spread_sign_streak": streak,
        "spread_momentum": spread_momentum,
        "history_valid_days": len(valid_7),
    }


def _signal_from_feature(feature: str, features: dict[str, Any]) -> dict[str, Any]:
    if feature == "yesterday_same_hour_spread_sign":
        sign = int(features.get(feature) or 0)
        if sign == 0:
            return {"direction": "insufficient", "prob_positive": None, "prob_negative": None, "strength": 0.0}
        prob_positive = 0.64 if sign > 0 else 0.36
        return {
            "direction": "positive" if sign > 0 else "negative",
            "prob_positive": prob_positive,
            "prob_negative": 1 - prob_positive,
            "strength": 0.28,
        }

    if feature in {"last_3_days_same_hour_positive_ratio", "last_7_days_same_hour_positive_ratio"}:
        ratio = features.get(feature)
        if ratio is None:
            return {"direction": "insufficient", "prob_positive": None, "prob_negative": None, "strength": 0.0}
        ratio = float(ratio)
        if ratio >= 0.60:
            return {
                "direction": "positive",
                "prob_positive": ratio,
                "prob_negative": 1 - ratio,
                "strength": abs(ratio - 0.5) * 2,
            }
        if ratio <= 0.40:
            return {
                "direction": "negative",
                "prob_positive": ratio,
                "prob_negative": 1 - ratio,
                "strength": abs(ratio - 0.5) * 2,
            }
        return {"direction": "insufficient", "prob_positive": ratio, "prob_negative": 1 - ratio, "strength": 0.0}

    if feature == "spread_sign_streak":
        streak = int(features.get(feature) or 0)
        if abs(streak) < 2:
            return {"direction": "insufficient", "prob_positive": None, "prob_negative": None, "strength": 0.0}
        strength = min(abs(streak) / 5, 1.0)
        prob_positive = 0.5 + (0.38 * strength if streak > 0 else -0.38 * strength)
        return {
            "direction": "positive" if streak > 0 else "negative",
            "prob_positive": prob_positive,
            "prob_negative": 1 - prob_positive,
            "strength": strength,
        }

    if feature == "spread_momentum":
        momentum = features.get(feature)
        if momentum is None:
            return {"direction": "insufficient", "prob_positive": None, "prob_negative": None, "strength": 0.0}
        momentum = float(momentum)
        if abs(momentum) < 1e-9:
            return {"direction": "insufficient", "prob_positive": None, "prob_negative": None, "strength": 0.0}
        scale = max(abs(momentum), 50.0)
        strength = min(abs(momentum) / scale, 1.0)
        prob_positive = 0.5 + (0.32 * strength if momentum > 0 else -0.32 * strength)
        return {
            "direction": "positive" if momentum > 0 else "negative",
            "prob_positive": prob_positive,
            "prob_negative": 1 - prob_positive,
            "strength": strength,
        }

    return {"direction": "insufficient", "prob_positive": None, "prob_negative": None, "strength": 0.0}


def _generate_auto_rule_candidates() -> list[dict[str, Any]]:
    features = list(CONTINUATION_FEATURE_LABELS)
    candidates: list[dict[str, Any]] = []
    for feature in features:
        candidates.append(
            {
                "rule_id": f"AUTO_{feature}",
                "rule_name": f"{CONTINUATION_FEATURE_LABELS[feature]}",
                "features": [feature],
            }
        )
    for index, left in enumerate(features):
        for right in features[index + 1 :]:
            candidates.append(
                {
                    "rule_id": f"AUTO_{left}+{right}",
                    "rule_name": f"{CONTINUATION_FEATURE_LABELS[left]} + {CONTINUATION_FEATURE_LABELS[right]}",
                    "features": [left, right],
                }
            )
    candidates.append(
        {
            "rule_id": "AUTO_ratio3+ratio7+streak",
            "rule_name": "近3日占比 + 近7日占比 + 连续性",
            "features": [
                "last_3_days_same_hour_positive_ratio",
                "last_7_days_same_hour_positive_ratio",
                "spread_sign_streak",
            ],
        }
    )
    return candidates


def _auto_candidate_from_rule_id(rule_id: Any) -> dict[str, Any]:
    text = str(rule_id or "").strip()
    candidates = {candidate["rule_id"]: candidate for candidate in _generate_auto_rule_candidates()}
    if text in candidates:
        return candidates[text]
    if not text.startswith("AUTO_"):
        raise ValueError(f"非自动探索规则 ID：{text}")
    feature_tokens = [token.strip() for token in text.removeprefix("AUTO_").split("+") if token.strip()]
    features = [AUTO_FEATURE_ALIASES.get(token, token) for token in feature_tokens]
    unknown = [feature for feature in features if feature not in CONTINUATION_FEATURE_LABELS]
    if unknown:
        raise ValueError(f"未知自动探索特征：{','.join(unknown)}")
    return {
        "rule_id": text,
        "rule_name": " + ".join(CONTINUATION_FEATURE_LABELS.get(feature, feature) for feature in features),
        "features": features,
    }


def _spread_history_counts(
    actuals_by_day: dict[str, dict[str, dict[str, Any]]],
    day: str,
    timepoint: str,
) -> dict[str, int]:
    positive = 0
    negative = 0
    neutral = 0
    for offset in range(1, 8):
        actual = actuals_by_day.get(_date_offset(day, offset), {}).get(timepoint)
        sign = _sign_from_spread(actual.get("spread") if actual else None)
        if sign > 0:
            positive += 1
        elif sign < 0:
            negative += 1
        else:
            neutral += 1
    return {
        "positive_count": positive,
        "negative_count": negative,
        "neutral_count": neutral,
        "valid_count": positive + negative,
    }


def _auto_query_item(
    params: dict[str, Any],
    candidate: dict[str, Any],
    timepoint: str,
    features: dict[str, Any],
    counts: dict[str, int],
) -> dict[str, Any]:
    prediction = _predict_auto_rule(candidate, features)
    sample_count = int(features.get("history_valid_days") or counts.get("valid_count") or 0)
    prob_positive = prediction.get("prob_positive")
    prob_negative = prediction.get("prob_negative")
    if prob_positive is None or prob_negative is None:
        prob_positive = 0.5
        prob_negative = 0.5
    prob_positive = round(max(0.0, min(1.0, float(prob_positive))), 4)
    prob_negative = round(max(0.0, min(1.0, float(prob_negative))), 4)
    fields = build_direction_fields(prob_positive, prob_negative, sample_count)
    insufficient = prediction.get("predicted_direction") == "insufficient" or sample_count <= 0
    fallback_reason = "" if not insufficient else "自动探索价差延续特征不足，当前时点按中性概率展示。"
    diagnostics = {
        "initial_samples": 7,
        "same_hour_samples": sample_count,
        "date_range_filtered_samples": sample_count,
        "holiday_filtered_samples": sample_count,
        "bidding_space_filtered_samples": sample_count,
        "renewable_filtered_samples": sample_count,
        "final_samples": sample_count,
        **counts,
        "before_filter_count": 7,
        "base_sample_count": sample_count,
        "renewable_filter_applied": False,
        "after_renewable_sample_count": sample_count,
        "dropped_most_step": "",
        "fallback_triggered": bool(insufficient),
        "fallback_reason": fallback_reason,
        "fallback_detail": fallback_reason,
        "sample_quality_comment": build_sample_quality_comment(sample_count, fields["confidence"]),
        "sample_window_mode": "auto_continuation_feature",
        "allowed_sample_months": [],
        "actual_history_days_loaded": sample_count,
        "actual_sample_count_before_filter": sample_count,
        "used_full_history": False,
    }
    key_factors = [CONTINUATION_FEATURE_LABELS.get(feature, feature) for feature in candidate["features"]]
    explain_text = (
        f"当前 {timepoint} 使用自动探索推荐规则 {candidate['rule_id']}。"
        f"关键因子为：{'、'.join(key_factors)}；基于近7日同小时真实日前/实时价差延续特征生成方向概率。"
        f"正价差概率 {round(prob_positive * 100)}%，负价差概率 {round(prob_negative * 100)}%，"
        f"可用历史同小时价差样本 {sample_count} 条。前端未参与概率计算。"
    )
    return {
        "province": params.get("province") or "宁夏",
        "target_date": params.get("target_date"),
        "timepoint": timepoint,
        "prob_positive": prob_positive,
        "prob_negative": prob_negative,
        "probability_type": "historical_frequency",
        "sample_count": sample_count,
        "rule_version": candidate["rule_id"],
        "fallback_triggered": bool(insufficient),
        "explain_text": explain_text,
        "diagnostics": diagnostics,
        **fields,
    }


def query_auto_rule_risk(params: dict[str, Any]) -> dict[str, Any]:
    province = params.get("province") or "宁夏"
    target_date = normalize_date(params.get("target_date") or datetime.now().strftime("%Y-%m-%d"))
    requested_timepoint = params.get("timepoint") or "all"
    candidate = _auto_candidate_from_rule_id(params.get("rule_version") or "")
    normalized = {
        **params,
        "province": province,
        "target_date": target_date,
        "rule_version": candidate["rule_id"],
    }
    full_day = _is_all_day_timepoint(requested_timepoint)
    timepoints = _timepoint_sequence() if full_day else [display_timepoint(normalize_hour(requested_timepoint) or 0)]
    _log("Risk Query", f"执行自动探索推荐规则查询：rule={candidate['rule_id']} timepoints={len(timepoints)}", "running")
    actuals_by_day = _preload_actuals_for_explorer(province, target_date, [target_date])
    items: list[dict[str, Any]] = []
    for timepoint in timepoints:
        features = _spread_history_features(actuals_by_day, target_date, timepoint)
        counts = _spread_history_counts(actuals_by_day, target_date, timepoint)
        items.append(_auto_query_item(normalized, candidate, timepoint, features, counts))

    non_empty = sum(1 for item in items if int(item.get("sample_count") or 0) > 0)
    source = "real" if non_empty else "real_empty"
    strong = [
        item["timepoint"]
        for item in items
        if item.get("direction_level") in {"强正向", "强负向"} and int(item.get("sample_count") or 0) > 0
    ]
    return {
        "request_id": f"risk-auto-{uuid.uuid4().hex[:12]}",
        "province": province,
        "target_date": target_date,
        "rule_version": candidate["rule_id"],
        "selected_rule_version": candidate["rule_id"],
        "daily_explanation": (
            f"当前主图已切换为自动探索推荐规则 {candidate['rule_id']}。"
            + (f"强方向信号主要集中在 {', '.join(strong[:6])}。" if strong else "当前未形成强方向信号。")
        ),
        "source": source,
        "status": "done",
        "task_id": None,
        "fallback_reason": "" if non_empty else "近7日同小时价差历史为空，自动探索规则无法形成有效样本。",
        "probability_type": "historical_frequency",
        "effective_sample_window": {"mode": "auto_continuation_feature", "lookback_days": 7},
        "actual_history_days_loaded": non_empty,
        "actual_sample_count_before_filter": non_empty,
        "used_full_history": False,
        "fallback_detail": "",
        "items": items,
        "logs": get_last_logs(),
    }


def _predict_auto_rule(candidate: dict[str, Any], features: dict[str, Any]) -> dict[str, Any]:
    signals = [_signal_from_feature(feature, features) for feature in candidate["features"]]
    usable = [signal for signal in signals if signal["direction"] in {"positive", "negative"}]
    if not usable:
        return {
            "predicted_direction": "insufficient",
            "prob_positive": None,
            "prob_negative": None,
            "is_strong_signal": False,
            "strength": 0.0,
        }

    signed_score = 0.0
    weight = 0.0
    for signal in usable:
        direction_sign = 1 if signal["direction"] == "positive" else -1
        signal_weight = max(float(signal.get("strength") or 0.0), 0.15)
        signed_score += direction_sign * signal_weight
        weight += signal_weight
    if weight <= 0:
        return {
            "predicted_direction": "insufficient",
            "prob_positive": None,
            "prob_negative": None,
            "is_strong_signal": False,
            "strength": 0.0,
        }
    normalized = signed_score / weight
    if abs(normalized) < 0.15:
        return {
            "predicted_direction": "insufficient",
            "prob_positive": 0.5,
            "prob_negative": 0.5,
            "is_strong_signal": False,
            "strength": abs(normalized),
        }
    prob_positive = 0.5 + min(abs(normalized) * 0.42, 0.42) * (1 if normalized > 0 else -1)
    prob_negative = 1 - prob_positive
    return {
        "predicted_direction": "positive" if normalized > 0 else "negative",
        "prob_positive": prob_positive,
        "prob_negative": prob_negative,
        "is_strong_signal": abs(prob_positive - prob_negative) >= 0.30,
        "strength": abs(normalized),
    }


def _auto_record(
    candidate: dict[str, Any],
    day: str,
    timepoint: str,
    features: dict[str, Any],
    actual: dict[str, Any] | None,
) -> dict[str, Any]:
    prediction = _predict_auto_rule(candidate, features)
    actual_direction_value = (actual or {}).get("actual_direction") or "unknown"
    predicted = prediction["predicted_direction"]
    is_insufficient = predicted == "insufficient"
    is_correct = predicted == actual_direction_value and predicted in {"positive", "negative"}
    return {
        "rule_id": candidate["rule_id"],
        "rule_name": candidate["rule_name"],
        "backtest_date": day,
        "timepoint": timepoint,
        "features": candidate["features"],
        "prob_positive": prediction["prob_positive"],
        "prob_negative": prediction["prob_negative"],
        "sample_count": 0 if is_insufficient else 1,
        "predicted_direction": predicted,
        "actual_direction": actual_direction_value,
        "is_strong_signal": bool(prediction["is_strong_signal"]),
        "is_correct": bool(is_correct),
        "is_insufficient": bool(is_insufficient),
        "spread": (actual or {}).get("spread"),
        "feature_values": features,
    }


def _calibration_monotonicity(records: list[dict[str, Any]]) -> str:
    usable = [
        record
        for record in records
        if not record["is_insufficient"]
        and record["actual_direction"] in {"positive", "negative"}
        and record.get("prob_positive") is not None
    ]
    if len(usable) < 4:
        return "样本不足"
    low = [record for record in usable if abs((record["prob_positive"] or 0.0) - 0.5) < 0.25]
    high = [record for record in usable if abs((record["prob_positive"] or 0.0) - 0.5) >= 0.25]
    if not low or not high:
        return "样本不足"
    low_acc = sum(1 for record in low if record["is_correct"]) / len(low)
    high_acc = sum(1 for record in high if record["is_correct"]) / len(high)
    return "基本单调" if high_acc >= low_acc else "局部波动"


def _profit_score(records: list[dict[str, Any]]) -> float:
    pnl_values: list[float] = []
    abs_spreads: list[float] = []
    for record in records:
        if record["is_insufficient"] or record["predicted_direction"] not in {"positive", "negative"}:
            continue
        try:
            spread = float(record.get("spread"))
        except (TypeError, ValueError):
            continue
        if spread == 0:
            continue
        direction_sign = 1 if record["predicted_direction"] == "positive" else -1
        pnl_values.append(direction_sign * spread)
        abs_spreads.append(abs(spread))
    if not pnl_values or not abs_spreads:
        return 0.0
    normalized = sum(pnl_values) / max(sum(abs_spreads), 1e-9)
    return round(max(0.0, min(1.0, (normalized + 1) / 2)) * 100, 2)


def _evaluate_auto_candidate(candidate: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(records)
    insufficient = sum(1 for record in records if record["is_insufficient"])
    usable = [
        record
        for record in records
        if not record["is_insufficient"]
        and record["predicted_direction"] in {"positive", "negative"}
        and record["actual_direction"] in {"positive", "negative"}
    ]
    strong = [record for record in usable if record["is_strong_signal"]]
    direction_accuracy = 0.0 if not usable else sum(1 for record in usable if record["is_correct"]) / len(usable)
    strong_accuracy = 0.0 if not strong else sum(1 for record in strong if record["is_correct"]) / len(strong)
    insufficient_rate = 1.0 if total == 0 else insufficient / total
    coverage = 0.0 if total == 0 else len(usable) / total
    profit = _profit_score(records)
    calibration = _calibration_monotonicity(records)
    calibration_bonus = 0.08 if calibration == "基本单调" else 0.03 if calibration == "样本不足" else 0.0
    score = (
        0.30 * strong_accuracy
        + 0.25 * direction_accuracy
        + 0.15 * coverage
        + 0.20 * (profit / 100)
        + calibration_bonus
        - 0.15 * insufficient_rate
    )
    return {
        "rule_id": candidate["rule_id"],
        "rule_name": candidate["rule_name"],
        "features": candidate["features"],
        "direction_accuracy": round(direction_accuracy, 4),
        "total_accuracy": round(direction_accuracy, 4),
        "strong_signal_accuracy": round(strong_accuracy, 4),
        "sample_count": len(usable),
        "sample_coverage": round(coverage, 4),
        "insufficient_rate": round(insufficient_rate, 4),
        "insufficient_sample_rate": round(insufficient_rate, 4),
        "profit_score": profit,
        "calibration_monotonicity": calibration,
        "calibration_status": calibration,
        "score": round(max(0.0, min(1.0, score)) * 100, 2),
        "is_tradeable": bool(len(usable) >= 2 and direction_accuracy >= 0.55 and insufficient_rate <= 0.50),
        "recommend_status": "候选",
    }


def _select_timepoint_best_rule(timepoint: str, evaluations: list[dict[str, Any]], target_features: dict[str, Any]) -> dict[str, Any]:
    if not evaluations:
        return {
            "timepoint": timepoint,
            "recommended_rule_id": "",
            "recommended_rule_name": "",
            "key_factors": [],
            "direction_accuracy": 0.0,
            "strong_signal_accuracy": 0.0,
            "sample_count": 0,
            "insufficient_rate": 1.0,
            "profit_score": 0.0,
            "calibration_monotonicity": "样本不足",
            "score": 0.0,
            "is_tradeable": False,
            "reason": "当前时点没有可评估的候选规则。",
            "explain_text": "当前时点没有可评估的候选规则。",
        }
    ranked = sorted(
        evaluations,
        key=lambda item: (
            item["is_tradeable"],
            item["score"],
            item["direction_accuracy"],
            item["profit_score"],
            -item["insufficient_rate"],
        ),
        reverse=True,
    )
    best = dict(ranked[0])
    key_factors = [CONTINUATION_FEATURE_LABELS.get(feature, feature) for feature in best.get("features", [])]
    trade_text = "可交易" if best["is_tradeable"] else "暂不建议直接交易"
    reason = (
        f"{timepoint} 推荐 {best['rule_name']}：方向命中率 {best['direction_accuracy']:.0%}，"
        f"强信号命中率 {best['strong_signal_accuracy']:.0%}，样本数 {best['sample_count']}，"
        f"收益评分 {best['profit_score']:.1f}，{trade_text}。"
    )
    return {
        "timepoint": timepoint,
        "recommended_rule_id": best["rule_id"],
        "recommended_rule_name": best["rule_name"],
        "key_factors": key_factors,
        "direction_accuracy": best["direction_accuracy"],
        "total_accuracy": best["direction_accuracy"],
        "strong_signal_accuracy": best["strong_signal_accuracy"],
        "sample_count": best["sample_count"],
        "sample_coverage": best["sample_coverage"],
        "insufficient_rate": best["insufficient_rate"],
        "insufficient_sample_rate": best["insufficient_rate"],
        "profit_score": best["profit_score"],
        "calibration_monotonicity": best["calibration_monotonicity"],
        "score": best["score"],
        "is_tradeable": best["is_tradeable"],
        "feature_values": target_features,
        "reason": reason,
        "explain_text": reason,
    }


def _run_timepoint_auto_explorer(params: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    province = params["province"]
    target_date = params["target_date"]
    dates = _backtest_dates(target_date, params.get("backtest_window") or "recent_14_days", None)
    candidates = _generate_auto_rule_candidates()
    _log("candidate_generator", f"auto feature candidate_generator started: {len(candidates)} continuation candidates", "running")
    _log("runner", f"timepoint explorer started dates={dates[0]}~{dates[-1]}, timepoints=24", "running")
    actuals_by_day = _preload_actuals_for_explorer(province, target_date, dates)
    loaded_days = sum(1 for day in dates if actuals_by_day.get(day))
    _log("runner", f"spread history loaded days={len(actuals_by_day)}, backtest_actual_days={loaded_days}")
    if loaded_days == 0:
        exc = MissingActualDirectionError("回测窗口内无实际日前/实时价差，无法运行分时点自动探索")
        exc.logs = get_last_logs()
        raise exc

    all_candidate_records: dict[str, list[dict[str, Any]]] = {candidate["rule_id"]: [] for candidate in candidates}
    timepoint_best_rules: list[dict[str, Any]] = []
    for timepoint in _timepoint_sequence():
        evaluations: list[dict[str, Any]] = []
        for candidate in candidates:
            records = []
            for day in dates:
                actual = actuals_by_day.get(day, {}).get(timepoint)
                features = _spread_history_features(actuals_by_day, day, timepoint)
                record = _auto_record(candidate, day, timepoint, features, actual)
                records.append(record)
                all_candidate_records[candidate["rule_id"]].append(record)
            evaluations.append(_evaluate_auto_candidate(candidate, records))
        target_features = _spread_history_features(actuals_by_day, target_date, timepoint)
        best = _select_timepoint_best_rule(timepoint, evaluations, target_features)
        timepoint_best_rules.append(best)

    _log("evaluator", "timepoint evaluator finished", "done")
    aggregate_results = [
        _evaluate_auto_candidate(candidate, all_candidate_records[candidate["rule_id"]])
        for candidate in candidates
    ]
    aggregate_results = sorted(aggregate_results, key=lambda item: item["score"], reverse=True)[:10]
    best_rule_counts: dict[str, int] = {}
    for item in timepoint_best_rules:
        rule_id = item.get("recommended_rule_id") or ""
        best_rule_counts[rule_id] = best_rule_counts.get(rule_id, 0) + 1
    top_rule_id = max(best_rule_counts, key=best_rule_counts.get) if best_rule_counts else ""
    for result in aggregate_results:
        result["recommend_status"] = "推荐" if result["rule_id"] == top_rule_id else "候选"

    tradeable_count = sum(1 for item in timepoint_best_rules if item.get("is_tradeable"))
    reason = (
        f"分时点自动探索完成：自动组合 {len(candidates)} 套价差延续候选规则，"
        f"24 个时点中 {tradeable_count} 个时点达到可交易门槛；"
        f"覆盖最多的候选规则为 {top_rule_id or '-'}。"
    )
    elapsed = time.perf_counter() - started
    return {
        "task_id": f"harness-auto-{uuid.uuid4().hex[:12]}",
        "status": "finished",
        "source": "real",
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "params": {
            **params,
            "candidate_generation": "auto_continuation_feature_combinations",
            "candidate_count": len(candidates),
        },
        "is_demo_result": False,
        "recommended_rule": top_rule_id,
        "recommended_rule_id": top_rule_id,
        "reason": reason,
        "recommended_reason": reason,
        "results": aggregate_results,
        "timepoint_recommendations": timepoint_best_rules,
        "timepoint_best_rules": timepoint_best_rules,
        "progress": 1.0,
        "message": f"分时点规则自动探索完成，耗时 {elapsed:.2f}s",
        "logs": [
            *get_last_logs(),
            _log("selector", f"timepoint_best_rules selected for 24 timepoints, tradeable={tradeable_count}"),
        ],
    }


def _preload_actual_directions(params: dict[str, Any], dates: list[str]) -> dict[str, dict[str, dict[str, Any]]]:
    actuals_by_day: dict[str, dict[str, dict[str, Any]]] = {}
    for day in dates:
        try:
            actuals_by_day[day] = actual_directions_for_date(day, params["province"])
        except Exception as exc:  # noqa: BLE001
            actuals_by_day[day] = {}
            _log("runner", f"{day} 实际日前/实时价差读取失败：{type(exc).__name__}: {exc}", "pending")
    return actuals_by_day


def _run_rule(
    rule: dict[str, Any],
    params: dict[str, Any],
    dates: list[str],
    actuals_by_day: dict[str, dict[str, dict[str, Any]]],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    timepoint = params["timepoint"]
    full_day = _is_all_day_timepoint(timepoint)
    _log("runner", f"rule {rule['rule_id']} running full_day={full_day}", "running")
    for day in dates:
        try:
            if full_day:
                risk = query_risk(
                    {
                        "province": params["province"],
                        "target_date": day,
                        "timepoint": "all",
                        "rule_version": rule["rule_name"],
                        "lookback_days": 180,
                    }
                )
                items_by_timepoint = {item.get("timepoint"): item for item in risk.get("items", [])}
                actuals = actuals_by_day.get(day, {})
                for item_timepoint in _timepoint_sequence():
                    item = items_by_timepoint.get(item_timepoint)
                    if item:
                        records.append(_record_from_item(rule, day, item, actuals.get(item_timepoint)))
                    else:
                        records.append(_empty_record(rule, day, item_timepoint, "Risk Query 未返回该时点结果"))
            else:
                risk = query_risk(
                    {
                        "province": params["province"],
                        "target_date": day,
                        "timepoint": timepoint,
                        "rule_version": rule["rule_name"],
                        "lookback_days": 180,
                    }
                )
                item = risk["items"][0] if risk.get("items") else {}
                if item:
                    actual = actuals_by_day.get(day, {}).get(timepoint)
                    records.append(_record_from_item(rule, day, item, actual))
                else:
                    records.append(_empty_record(rule, day, timepoint, "Risk Query 未返回结果"))
        except Exception as exc:  # noqa: BLE001
            if full_day:
                for item_timepoint in _timepoint_sequence():
                    records.append(_empty_record(rule, day, item_timepoint, f"{type(exc).__name__}: {exc}"))
            else:
                records.append(_empty_record(rule, day, timepoint, f"{type(exc).__name__}: {exc}"))
    _log("runner", f"rule {rule['rule_id']} finished records={len(records)}")
    return records


def _accuracy(records: list[dict[str, Any]], *, strong_only: bool = False) -> float:
    usable = [
        r
        for r in records
        if not r["is_insufficient"]
        and r["predicted_direction"] in {"positive", "negative"}
        and r["actual_direction"] in {"positive", "negative"}
        and (not strong_only or r["is_strong_signal"])
    ]
    if not usable:
        return 0.0
    return sum(1 for r in usable if r["is_correct"]) / len(usable)


def _calibration(records: list[dict[str, Any]]) -> str:
    usable = [r for r in records if not r["is_insufficient"] and r["actual_direction"] in {"positive", "negative"}]
    if len(usable) < 4:
        return "样本不足"
    low = [r for r in usable if abs((r["prob_positive"] or 0.0) - (r["prob_negative"] or 0.0)) < 0.30]
    high = [r for r in usable if abs((r["prob_positive"] or 0.0) - (r["prob_negative"] or 0.0)) >= 0.30]
    if not low or not high:
        return "样本不足"
    low_acc = sum(1 for r in low if r["is_correct"]) / len(low)
    high_acc = sum(1 for r in high if r["is_correct"]) / len(high)
    return "基本单调" if high_acc >= low_acc else "局部波动"


def _evaluate(rule: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(records)
    insufficient = sum(1 for r in records if r["is_insufficient"])
    sample_coverage = 0.0 if total == 0 else (total - insufficient) / total
    insufficient_rate = 0.0 if total == 0 else insufficient / total
    total_accuracy = _accuracy(records)
    strong_accuracy = _accuracy(records, strong_only=True)
    calibration = _calibration(records)
    score = (
        0.35 * strong_accuracy
        + 0.25 * total_accuracy
        + 0.20 * sample_coverage
        - 0.20 * insufficient_rate
    )
    return {
        "rule_id": rule["rule_id"],
        "rule_name": rule["rule_name"].replace(f"{rule['rule_id']} ", ""),
        "total_accuracy": round(total_accuracy, 4),
        "strong_signal_accuracy": round(strong_accuracy, 4),
        "sample_coverage": round(sample_coverage, 4),
        "insufficient_sample_rate": round(insufficient_rate, 4),
        "calibration_status": calibration,
        "score": round(max(0.0, min(1.0, score)) * 100, 2),
        "recommend_status": "候选",
    }


def _select(results: list[dict[str, Any]]) -> tuple[str, str, list[dict[str, Any]]]:
    eligible = [
        item
        for item in results
        if item["sample_coverage"] >= 0.60
        and item["insufficient_sample_rate"] <= 0.40
        and item["calibration_status"] != "明显异常"
    ]
    ranked = sorted(
        eligible or results,
        key=lambda item: (
            item["strong_signal_accuracy"],
            item["sample_coverage"],
            -item["insufficient_sample_rate"],
            item["score"],
        ),
        reverse=True,
    )
    recommended = ranked[0] if ranked and (eligible or ranked[0]["sample_coverage"] >= 0.3) else None
    for result in results:
        if recommended and result["rule_id"] == recommended["rule_id"]:
            result["recommend_status"] = "推荐"
        elif result["sample_coverage"] < 0.60 or result["insufficient_sample_rate"] > 0.40:
            result["recommend_status"] = "不推荐"
        else:
            result["recommend_status"] = "候选"
    if not recommended:
        return "", "无可推荐规则：候选结果为空。", results
    reason = (
        f"推荐 {recommended['rule_id']} 规则：强信号命中率为 {recommended['strong_signal_accuracy']:.0%}，"
        f"样本覆盖率为 {recommended['sample_coverage']:.0%}，样本不足率为 {recommended['insufficient_sample_rate']:.0%}，"
        "已通过最小覆盖率和样本不足率门槛。"
    )
    return recommended["rule_id"], reason, results


def _select_by_timepoint(
    rules: list[dict[str, Any]],
    all_records: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    recommendations: list[dict[str, Any]] = []
    for timepoint in _timepoint_sequence():
        scoped_results = [
            _evaluate(rule, [record for record in all_records[rule["rule_id"]] if record["timepoint"] == timepoint])
            for rule in rules
        ]
        recommended_rule_id, reason, scoped_results = _select(scoped_results)
        recommended = next((item for item in scoped_results if item["rule_id"] == recommended_rule_id), None)
        recommendations.append(
            {
                "timepoint": timepoint,
                "recommended_rule_id": recommended_rule_id,
                "recommended_rule_name": recommended["rule_name"] if recommended else "",
                "score": recommended["score"] if recommended else 0.0,
                "total_accuracy": recommended["total_accuracy"] if recommended else 0.0,
                "strong_signal_accuracy": recommended["strong_signal_accuracy"] if recommended else 0.0,
                "sample_coverage": recommended["sample_coverage"] if recommended else 0.0,
                "insufficient_sample_rate": recommended["insufficient_sample_rate"] if recommended else 1.0,
                "reason": reason,
            }
        )
    return recommendations


def _timepoint_summary(recommendations: list[dict[str, Any]]) -> str:
    if not recommendations:
        return ""
    counts: dict[str, int] = {}
    for item in recommendations:
        rule_id = item.get("recommended_rule_id") or "-"
        counts[rule_id] = counts.get(rule_id, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: item[1], reverse=True)
    parts = [f"{rule_id} 覆盖 {count} 个时点" for rule_id, count in ranked if rule_id != "-"]
    return "全日分时点择优结果：" + "，".join(parts[:5]) + "。"


def run_harness(params: dict[str, Any]) -> dict[str, Any]:
    _reset_logs()
    province = params.get("province") or "宁夏"
    target_date = normalize_date(params.get("target_date") or datetime.now().strftime("%Y-%m-%d"))
    timepoint = params.get("timepoint") or "12:00"
    full_day = _is_all_day_timepoint(timepoint)
    if full_day:
        timepoint = "all"
    else:
        timepoint = display_timepoint(normalize_hour(timepoint) or 12)
    normalized_auto = {
        "province": province,
        "target_date": target_date,
        "timepoint": "all",
        "requested_timepoint": timepoint,
        "backtest_window": params.get("backtest_window") or "recent_14_days",
    }
    return _run_timepoint_auto_explorer(normalized_auto)

    started = time.perf_counter()
    province_rules = province_router.get_rules(province)
    default_candidate_ids = ["A", "B", "C", "D", "E1", "E2", "E3"]
    if "F" in province_rules:
        default_candidate_ids.append("F")
    candidate_ids = params.get("candidate_rules") or default_candidate_ids
    candidate_ids = [str(item).strip().upper() for item in candidate_ids if str(item).strip()]
    candidate_ids = _compact_candidate_ids(province, candidate_ids, province_rules)
    if not candidate_ids:
        candidate_ids = ["A"]
    rules = [_rule_from_id(rule_id, province_rules) for rule_id in candidate_ids]
    max_backtest_days = None
    if _is_heavy_harness_province(province):
        max_backtest_days = HEAVY_FULL_DAY_BACKTEST_DAYS if full_day else HEAVY_SINGLE_BACKTEST_DAYS
    dates = _backtest_dates(target_date, params.get("backtest_window") or "recent_14_days", max_backtest_days)
    normalized = {
        "province": province,
        "target_date": target_date,
        "timepoint": timepoint,
        "backtest_window": params.get("backtest_window") or "recent_14_days",
        "candidate_rules": candidate_ids,
    }

    _log("candidate_generator", f"candidate_generator started: {','.join(candidate_ids)}", "running")
    _log("runner", f"runner started dates={dates[0]}~{dates[-1]}, timepoint={timepoint}, full_day={full_day}", "running")
    if max_backtest_days is not None:
        _log(
            "runner",
            f"{province} Harness fast mode：本次回测日期数={len(dates)}，用于控制甘肃/河北南网真实库查询耗时",
            "pending",
        )
    if any(rule.get("primary_factor") == "ens_weather" or rule.get("secondary_factor") == "ens_weather" for rule in rules):
        preload_start = (pd.Timestamp(dates[0]) - pd.Timedelta(days=180)).strftime("%Y-%m-%d")
        preload_end = dates[-1]
        preload_hour = None if full_day else normalize_hour(timepoint)
        features = load_ens_weather_features(preload_start, preload_end, province=province, hour_filter=preload_hour)
        _log(
            "runner",
            f"ENS weather cache preloaded rows={len(features)}, range={preload_start}~{preload_end}, hour={preload_hour or 'all'}, table={get_ens_weather_last_table() or '-'}",
        )
    actuals_by_day = _preload_actual_directions(normalized, dates)
    _log("runner", f"actual directions preloaded days={sum(1 for item in actuals_by_day.values() if item)}")
    all_records: dict[str, list[dict[str, Any]]] = {}
    for rule in rules:
        all_records[rule["rule_id"]] = _run_rule(rule, normalized, dates, actuals_by_day)

    if not any(r["actual_direction"] in {"positive", "negative", "neutral"} for records in all_records.values() for r in records):
        exc = MissingActualDirectionError("缺少真实价差读取入口或回测窗口内无实际日前/实时价格")
        exc.logs = get_last_logs()
        raise exc

    _log("evaluator", "evaluator started", "running")
    results = [_evaluate(rule, all_records[rule["rule_id"]]) for rule in rules]
    _log("selector", "selector started", "running")
    recommended_rule_id, reason, results = _select(results)
    timepoint_recommendations = _select_by_timepoint(rules, all_records) if full_day else []
    if timepoint_recommendations:
        _log("selector", "timepoint-level recommended rules selected")
        summary = _timepoint_summary(timepoint_recommendations)
        if summary:
            reason = f"{reason} {summary}"
    _log("selector", f"recommended_rule selected: {recommended_rule_id}")
    elapsed = time.perf_counter() - started
    return {
        "task_id": f"harness-real-{uuid.uuid4().hex[:12]}",
        "status": "finished",
        "source": "real",
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "params": normalized,
        "is_demo_result": False,
        "recommended_rule": recommended_rule_id,
        "recommended_rule_id": recommended_rule_id,
        "reason": reason,
        "recommended_reason": reason,
        "results": results,
        "timepoint_recommendations": timepoint_recommendations,
        "progress": 1.0,
        "message": f"真实 Harness MVP 完成，耗时 {elapsed:.2f}s",
        "logs": get_last_logs(),
    }
