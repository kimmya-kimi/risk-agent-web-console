#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import traceback
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.sans-serif"] = [
    "PingFang SC",
    "Hiragino Sans GB",
    "Arial Unicode MS",
    "SimHei",
    "DejaVu Sans",
]
plt.rcParams["axes.unicode_minus"] = False


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from risk_skills.harness_skill import (  # noqa: E402
    _auto_candidate_from_rule_id,
    _auto_query_item,
    _spread_history_counts,
    _spread_history_features,
    run_harness,
)
from risk_skills.risk_query_skill import actual_directions_for_date, query_risk  # noqa: E402


PROVINCES = ["宁夏", "甘肃", "河北南网", "新疆", "山东"]
PROVINCE_SLUGS = {
    "宁夏": "ningxia",
    "甘肃": "gansu",
    "河北南网": "hebei_south",
    "新疆": "xinjiang",
    "山东": "shandong",
}
TIMEPOINTS = [f"{hour:02d}:00" for hour in range(24)]
DEFAULT_RULE = "auto"
PNL_MODE = "direction_spread"
STRATEGY_NAME = "自动探索动态择优策略"
STRATEGY_MODE = "auto_dynamic_selection"
RULE_DISPLAY_NAME = "分时点自动探索最优规则组合"
CURRENT_BEST_CAVEAT = "当前为一次性历史表现回看，不代表严格 walk-forward 交易回测。"
STRATEGY_CAVEAT = "本次回测对象为自动探索动态择优策略，而非单条固定规则。系统在每个日期、每个时点使用自动探索推荐规则生成方向判断，并用该目标时点真实日前-实时价差计算方向收益。"
PNL_CAVEAT = "收益公式：方向收益 = 预测方向系数 × 实际价差，其中实际价差 = 实际日前价格 - 实际实时价格。当前收益为方向收益代理指标，不代表完整真实交易结算收益。"
WALK_FORWARD_CAVEAT = "逐日前推验证参数已保留，但本脚本当前未启用严格逐日前推验证；本次仍按当前最优规则回看口径生成离线汇报结果。"


FIELD_LABEL_CONFIG = json.loads((PROJECT_ROOT / "configs" / "field_labels.json").read_text(encoding="utf-8"))
FIELD_LABELS: dict[str, str] = FIELD_LABEL_CONFIG.get("fields", {})
VALUE_LABELS: dict[str, dict[str, str]] = FIELD_LABEL_CONFIG.get("values", {})


def field_label(field: str) -> str:
    return FIELD_LABELS.get(field, field)


def value_label(field: str, value: Any) -> Any:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return VALUE_LABELS.get("boolean", {}).get(str(value).lower(), "是" if value else "否")
    text = str(value)
    if field in {"predicted_direction", "actual_direction"}:
        return VALUE_LABELS.get("direction", {}).get(text, text)
    return VALUE_LABELS.get(field, {}).get(text, VALUE_LABELS.get("status", {}).get(text, text))


def md_metric(field: str, value: Any) -> str:
    return f"- {field_label(field)}：{value_label(field, value)}"


@dataclass
class RuleSelection:
    selected_rule: str
    rule_source: str
    reason: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="一次性离线生成最近 3 个月多省份自动探索最优规则方向收益回测结果。"
    )
    parser.add_argument("--province", default="all", help="all / 宁夏 / 新疆 / 山东 / 甘肃 / 河北南网")
    parser.add_argument("--start-date", default="", help="YYYY-MM-DD，默认使用可用最大日期向前约 3 个月")
    parser.add_argument("--end-date", default="", help="YYYY-MM-DD，默认按省份查找可用最大日期")
    parser.add_argument("--timepoint", default="all", help="all 或 14:00")
    parser.add_argument(
        "--output-dir",
        default=str(PROJECT_ROOT / "outputs" / "oneoff_multi_province_auto_best_profit_backtest"),
    )
    parser.add_argument("--mode", default="current_best", choices=["current_best", "walk_forward"])
    parser.add_argument("--api-base", default="http://127.0.0.1:8010")
    return parser.parse_args()


def parse_date(value: str) -> date:
    return datetime.strptime(value.replace("/", "-"), "%Y-%m-%d").date()


def date_text(value: date) -> str:
    return value.strftime("%Y-%m-%d")


def subtract_months(value: date, months: int) -> date:
    month = value.month - months
    year = value.year
    while month <= 0:
        month += 12
        year -= 1
    month_lengths = [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return date(year, month, min(value.day, month_lengths[month - 1]))


def date_range(start: date, end: date) -> list[str]:
    if start > end:
        return []
    out = []
    current = start
    while current <= end:
        out.append(date_text(current))
        current += timedelta(days=1)
    return out


def choose_provinces(value: str) -> list[str]:
    text = str(value or "all").strip()
    if text.lower() == "all":
        return PROVINCES
    if text not in PROVINCES:
        raise SystemExit(f"不支持的省份：{text}。可选：all, {', '.join(PROVINCES)}")
    return [text]


def choose_timepoints(value: str) -> list[str]:
    text = str(value or "all").strip()
    if text.lower() in {"all", "全日"}:
        return TIMEPOINTS
    if text not in TIMEPOINTS:
        raise SystemExit(f"不支持的时点：{text}。格式应为 00:00 到 23:00，或 all")
    return [text]


def safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def prediction_direction(item: dict[str, Any]) -> str:
    direction_level = str(item.get("direction_level") or "")
    if direction_level == "样本不足":
        return "insufficient"
    try:
        sample_count = int(item.get("sample_count") or 0)
    except (TypeError, ValueError):
        sample_count = 0
    if sample_count <= 0:
        return "insufficient"
    prob_positive = safe_float(item.get("prob_positive"))
    prob_negative = safe_float(item.get("prob_negative"))
    if prob_positive is None or prob_negative is None:
        return "insufficient"
    if prob_positive > prob_negative:
        return "positive"
    if prob_negative > prob_positive:
        return "negative"
    return "neutral"


def direction_sign(direction: str) -> int:
    if direction == "positive":
        return 1
    if direction == "negative":
        return -1
    return 0


def actual_fields(actual: dict[str, Any] | None) -> dict[str, Any]:
    if not actual:
        return {
            "actual_dayahead_price": None,
            "actual_realtime_price": None,
            "actual_spread": None,
            "actual_direction": "missing",
            "actual_missing": True,
            "zero_spread": False,
        }
    dayahead = safe_float(actual.get("dayahead_price"))
    realtime = safe_float(actual.get("realtime_price"))
    if dayahead is None or realtime is None:
        return {
            "actual_dayahead_price": dayahead,
            "actual_realtime_price": realtime,
            "actual_spread": None,
            "actual_direction": "missing",
            "actual_missing": True,
            "zero_spread": False,
        }
    spread = dayahead - realtime
    if spread > 0:
        actual_direction = "positive"
    elif spread < 0:
        actual_direction = "negative"
    else:
        actual_direction = "neutral"
    return {
        "actual_dayahead_price": round(dayahead, 6),
        "actual_realtime_price": round(realtime, 6),
        "actual_spread": round(spread, 6),
        "actual_direction": actual_direction,
        "actual_missing": False,
        "zero_spread": abs(spread) < 1e-9,
    }


def strategy_pnl(predicted: str, actual_spread: Any) -> tuple[float | None, bool | None]:
    spread = safe_float(actual_spread)
    if spread is None:
        return None, None
    sign = direction_sign(predicted)
    if sign == 0:
        return 0.0, None
    pnl = round(sign * spread, 6)
    return pnl, pnl > 0


def diagnostics_summary(item: dict[str, Any]) -> str:
    diagnostics = item.get("diagnostics") or {}
    parts = [
        f"final_samples={diagnostics.get('final_samples', item.get('sample_count', '-'))}",
        f"sample_window_mode={diagnostics.get('sample_window_mode', '-')}",
    ]
    fallback_reason = diagnostics.get("fallback_reason") or ""
    if fallback_reason:
        parts.append(f"fallback_reason={fallback_reason}")
    return "; ".join(str(part) for part in parts)


def find_available_end_date(province: str, latest: date | None = None) -> date | None:
    latest = latest or date.today()
    for offset in range(0, 180):
        candidate = latest - timedelta(days=offset)
        try:
            actuals = actual_directions_for_date(date_text(candidate), province)
        except Exception:
            continue
        if actuals:
            return candidate
    return None


def load_actuals_by_date(province: str, days: list[str], warnings: list[str]) -> dict[str, dict[str, dict[str, Any]]]:
    cache: dict[str, dict[str, dict[str, Any]]] = {}
    for day in days:
        try:
            cache[day] = actual_directions_for_date(day, province)
        except Exception as exc:  # noqa: BLE001
            cache[day] = {}
            warnings.append(f"{day} 真实日前/实时价格读取失败：{type(exc).__name__}: {exc}")
    return cache


def select_current_best_rules(
    province: str,
    end_date: str,
    timepoints: list[str],
    mode: str,
    warnings: list[str],
) -> dict[str, RuleSelection]:
    if mode == "walk_forward":
        warnings.append(WALK_FORWARD_CAVEAT)
    try:
        harness = run_harness(
            {
                "province": province,
                "target_date": end_date,
                "timepoint": "all",
                "backtest_window": "recent_14_days",
            }
        )
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"本省份未能获取真实自动探索推荐规则，使用默认规则回看。原因：{type(exc).__name__}: {exc}")
        return {
            timepoint: RuleSelection(DEFAULT_RULE, "default", "Harness 不可用，回退默认规则。")
            for timepoint in timepoints
        }

    recommendations = harness.get("timepoint_best_rules") or harness.get("timepoint_recommendations") or []
    by_timepoint: dict[str, RuleSelection] = {}
    for item in recommendations:
        timepoint = str(item.get("timepoint") or "")
        rule_id = str(item.get("recommended_rule_id") or "").strip()
        if timepoint and rule_id:
            by_timepoint[timepoint] = RuleSelection(
                selected_rule=rule_id,
                rule_source="harness",
                reason=str(item.get("reason") or harness.get("recommended_reason") or ""),
            )

    aggregate_rule = str(harness.get("recommended_rule_id") or harness.get("recommended_rule") or "").strip()
    if not aggregate_rule:
        aggregate_rule = DEFAULT_RULE
        aggregate_source = "default"
        aggregate_reason = "Harness 未返回 recommended_rule，回退默认规则。"
        warnings.append("本省份未能获取真实自动探索推荐规则，使用默认规则回看。")
    else:
        aggregate_source = "harness" if harness.get("source") == "real" else "fallback"
        aggregate_reason = str(harness.get("recommended_reason") or harness.get("reason") or "")

    out: dict[str, RuleSelection] = {}
    for timepoint in timepoints:
        if timepoint in by_timepoint:
            out[timepoint] = by_timepoint[timepoint]
        elif aggregate_rule.startswith("AUTO_"):
            out[timepoint] = RuleSelection(aggregate_rule, aggregate_source if aggregate_source == "harness" else "auto", aggregate_reason)
        else:
            out[timepoint] = RuleSelection(aggregate_rule, aggregate_source, aggregate_reason)
    return out


def query_prediction(province: str, target_date: str, timepoint: str, rule: RuleSelection) -> tuple[dict[str, Any], dict[str, Any]]:
    response = query_risk(
        {
            "province": province,
            "target_date": target_date,
            "timepoint": timepoint,
            "rule_version": rule.selected_rule,
            "active_rule": rule.selected_rule,
            "active_rule_source": "harness" if rule.rule_source == "harness" else "manual",
        }
    )
    items = response.get("items") or []
    item = items[0] if items else {}
    return response, item


def query_prediction_batch(
    province: str,
    target_date: str,
    timepoints: list[str],
    rule: RuleSelection,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    query_timepoint = "all" if len(timepoints) > 1 else timepoints[0]
    response = query_risk(
        {
            "province": province,
            "target_date": target_date,
            "timepoint": query_timepoint,
            "rule_version": rule.selected_rule,
            "active_rule": rule.selected_rule,
            "active_rule_source": "harness" if rule.rule_source == "harness" else "manual",
        }
    )
    items = response.get("items") or []
    return response, {str(item.get("timepoint") or ""): item for item in items if isinstance(item, dict)}


def query_auto_prediction_batch_from_cache(
    province: str,
    target_date: str,
    timepoints: list[str],
    rule: RuleSelection,
    actuals_by_date: dict[str, dict[str, dict[str, Any]]],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    candidate = _auto_candidate_from_rule_id(rule.selected_rule)
    params = {
        "province": province,
        "target_date": target_date,
        "rule_version": candidate["rule_id"],
    }
    items_by_timepoint: dict[str, dict[str, Any]] = {}
    for timepoint in timepoints:
        features = _spread_history_features(actuals_by_date, target_date, timepoint)
        counts = _spread_history_counts(actuals_by_date, target_date, timepoint)
        items_by_timepoint[timepoint] = _auto_query_item(params, candidate, timepoint, features, counts)
    non_empty = sum(1 for item in items_by_timepoint.values() if int(item.get("sample_count") or 0) > 0)
    response = {
        "request_id": f"oneoff-auto-{province}-{target_date}-{candidate['rule_id']}",
        "province": province,
        "target_date": target_date,
        "rule_version": candidate["rule_id"],
        "selected_rule_version": candidate["rule_id"],
        "source": "real" if non_empty else "real_empty",
        "status": "done",
        "fallback_reason": "" if non_empty else "近7日同小时价差历史为空，自动探索规则无法形成有效样本。",
        "items": list(items_by_timepoint.values()),
    }
    return response, items_by_timepoint


def empty_record(
    province: str,
    target_date: str,
    timepoint: str,
    rule: RuleSelection,
    actual: dict[str, Any] | None,
    error: str,
) -> dict[str, Any]:
    fields = actual_fields(actual)
    return {
        "province": province,
        "target_date": target_date,
        "timepoint": timepoint,
        "selected_rule": rule.selected_rule,
        "rule_source": "fallback",
        "prediction_mode": STRATEGY_MODE,
        "prob_positive": None,
        "prob_negative": None,
        "direction_level": "样本不足",
        "predicted_direction": "insufficient",
        **fields,
        "direction": 0,
        "strategy_pnl": None if fields["actual_missing"] else 0.0,
        "is_profitable": None,
        "sample_count": 0,
        "source": "query_failed",
        "fallback_reason": error,
        "diagnostics_summary": f"query_failed={error}",
    }


def build_trade_record(
    province: str,
    target_date: str,
    timepoint: str,
    rule: RuleSelection,
    response: dict[str, Any],
    item: dict[str, Any],
    actual: dict[str, Any] | None,
) -> dict[str, Any]:
    predicted = prediction_direction(item)
    fields = actual_fields(actual)
    pnl, profitable = strategy_pnl(predicted, fields["actual_spread"])
    diagnostics = item.get("diagnostics") or {}
    return {
        "province": province,
        "target_date": target_date,
        "timepoint": timepoint,
        "selected_rule": rule.selected_rule,
        "rule_source": rule.rule_source,
        "prediction_mode": STRATEGY_MODE,
        "prob_positive": item.get("prob_positive"),
        "prob_negative": item.get("prob_negative"),
        "direction_level": item.get("direction_level") or "",
        "predicted_direction": predicted,
        **fields,
        "direction": direction_sign(predicted),
        "strategy_pnl": pnl,
        "is_profitable": profitable,
        "sample_count": item.get("sample_count") or 0,
        "source": response.get("source") or item.get("source") or "",
        "fallback_reason": diagnostics.get("fallback_reason") or response.get("fallback_reason") or "",
        "diagnostics_summary": diagnostics_summary(item),
    }


def mean(values: Iterable[float]) -> float | None:
    values = list(values)
    return round(sum(values) / len(values), 6) if values else None


def win_rate(records: list[dict[str, Any]]) -> float | None:
    trades = [r for r in records if r.get("predicted_direction") in {"positive", "negative"} and r.get("strategy_pnl") is not None]
    if not trades:
        return None
    return round(sum(1 for r in trades if r.get("is_profitable") is True) / len(trades), 6)


def direction_accuracy(records: list[dict[str, Any]]) -> float | None:
    trades = [
        r
        for r in records
        if r.get("predicted_direction") in {"positive", "negative"}
        and r.get("actual_direction") in {"positive", "negative"}
        and r.get("strategy_pnl") is not None
    ]
    if not trades:
        return None
    return round(sum(1 for r in trades if r.get("predicted_direction") == r.get("actual_direction")) / len(trades), 6)


def profit_factor(records: list[dict[str, Any]]) -> float | None:
    gains = [float(r["strategy_pnl"]) for r in records if r.get("strategy_pnl") is not None and float(r["strategy_pnl"]) > 0]
    losses = [float(r["strategy_pnl"]) for r in records if r.get("strategy_pnl") is not None and float(r["strategy_pnl"]) < 0]
    if not losses:
        return None
    return round(sum(gains) / abs(sum(losses)), 6)


def summarize_records(province: str, records: list[dict[str, Any]], start_date: str, end_date: str, mode: str, warnings: list[str]) -> dict[str, Any]:
    total = len(records)
    trade_records = [r for r in records if r.get("predicted_direction") in {"positive", "negative"} and r.get("strategy_pnl") is not None]
    pnl_values = [float(r["strategy_pnl"]) for r in trade_records if r.get("strategy_pnl") is not None]
    actual_missing_count = sum(1 for r in records if r.get("actual_missing") is True)
    zero_spread_count = sum(1 for r in records if r.get("zero_spread") is True)
    insufficient_count = sum(1 for r in records if r.get("predicted_direction") == "insufficient")
    fallback_count = sum(1 for r in records if r.get("source") not in {"real", "real_empty", "cached"})
    actual_missing_rate = round(actual_missing_count / total, 6) if total else 1.0
    zero_spread_rate = round(zero_spread_count / total, 6) if total else 0.0
    insufficient_sample_rate = round(insufficient_count / total, 6) if total else None

    if actual_missing_rate >= 0.3:
        warnings.append("该省份真实价格缺失率较高，价格口径可能存在问题，需要进一步核验。")
    if zero_spread_rate >= 0.2:
        warnings.append("该省份 0 价差比例较高，价格口径可能存在问题，需要进一步核验。")
    if fallback_count:
        warnings.append(f"存在 {fallback_count} 条非真实或缓存查询结果，需查看 trade_records.csv 中“数据来源”与“降级原因”。")
    if insufficient_sample_rate is not None and insufficient_sample_rate >= 0.5:
        warnings.append("样本不足比例较高，方向信号可交易性有限。")

    if not records:
        result_status = "unavailable"
        status_reason = "未生成任何回测记录。"
    elif len(trade_records) == 0 or actual_missing_count == total:
        result_status = "unavailable"
        status_reason = "无可交易方向记录，或真实价格全部缺失。"
    elif actual_missing_rate >= 0.3 or zero_spread_rate >= 0.2 or (insufficient_sample_rate or 0) >= 0.5:
        result_status = "partial"
        status_reason = "可形成部分收益回看，但存在价格缺失、0 价差或样本不足问题。"
    else:
        result_status = "available"
        status_reason = "数据基本可用，能形成方向收益回看结论。"

    selected_rules = [str(r.get("selected_rule") or "") for r in records if r.get("selected_rule")]
    pnl_by_tp: dict[str, float] = defaultdict(float)
    for record in trade_records:
        pnl_by_tp[str(record["timepoint"])] += float(record.get("strategy_pnl") or 0.0)
    positive_rank = sorted(pnl_by_tp.items(), key=lambda item: item[1], reverse=True)[:5]
    negative_rank = sorted(pnl_by_tp.items(), key=lambda item: item[1])[:5]

    return {
        "province": province,
        "result_status": result_status,
        "status_reason": status_reason,
        "start_date": start_date,
        "end_date": end_date,
        "mode": mode,
        "strategy_name": STRATEGY_NAME,
        "strategy_mode": STRATEGY_MODE,
        "backtest_mode": mode,
        "rule_display_name": RULE_DISPLAY_NAME,
        "uses_per_timepoint_rules": True,
        "pnl_mode": PNL_MODE,
        "total_pnl": round(sum(pnl_values), 6) if pnl_values else None,
        "trade_count": len(trade_records),
        "direction_accuracy": direction_accuracy(records),
        "win_rate": win_rate(records),
        "avg_pnl_per_trade": mean(pnl_values),
        "max_gain": round(max(pnl_values), 6) if pnl_values else None,
        "max_loss": round(min(pnl_values), 6) if pnl_values else None,
        "profit_factor": profit_factor(records),
        "insufficient_sample_rate": insufficient_sample_rate,
        "actual_missing_rate": actual_missing_rate,
        "zero_spread_rate": zero_spread_rate,
        "actual_missing_count": actual_missing_count,
        "zero_spread_count": zero_spread_count,
        "most_selected_rule": Counter(selected_rules).most_common(1)[0][0] if selected_rules else None,
        "top_positive_timepoints": [{"timepoint": tp, "total_pnl": round(value, 6)} for tp, value in positive_rank],
        "top_negative_timepoints": [{"timepoint": tp, "total_pnl": round(value, 6)} for tp, value in negative_rank],
        "warnings": sorted(set(warnings)),
    }


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header_fields = [field_label(field) for field in fields]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header_fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field_label(field): value_label(field, row.get(field)) for field in fields})


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def group_records(records: list[dict[str, Any]], key_fields: list[str]) -> dict[tuple[Any, ...], list[dict[str, Any]]]:
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        groups[tuple(record.get(field) for field in key_fields)].append(record)
    return groups


def build_daily_pnl(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cumulative = 0.0
    rows = []
    for (day,), scoped in sorted(group_records(records, ["target_date"]).items()):
        pnl = sum(float(r["strategy_pnl"]) for r in scoped if r.get("strategy_pnl") is not None)
        cumulative += pnl
        trades = [r for r in scoped if r.get("predicted_direction") in {"positive", "negative"} and r.get("strategy_pnl") is not None]
        rows.append(
            {
                "date": day,
                "daily_pnl": round(pnl, 6),
                "cumulative_pnl": round(cumulative, 6),
                "trade_count": len(trades),
                "win_rate": win_rate(scoped),
                "actual_missing_count": sum(1 for r in scoped if r.get("actual_missing") is True),
            }
        )
    return rows


def metric_rows_by_month(province: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        target_date = str(record.get("target_date") or "")
        month = target_date[:7] if len(target_date) >= 7 else "-"
        groups[(month,)].append(record)

    for (month,), scoped in sorted(groups.items()):
        dates = sorted({str(r.get("target_date") or "") for r in scoped if r.get("target_date")})
        trade_records = [
            r
            for r in scoped
            if r.get("predicted_direction") in {"positive", "negative"} and r.get("strategy_pnl") is not None
        ]
        pnl_values = [float(r["strategy_pnl"]) for r in trade_records if r.get("strategy_pnl") is not None]
        total = len(scoped)
        actual_missing_rate = round(sum(1 for r in scoped if r.get("actual_missing") is True) / total, 6) if total else 1.0
        zero_spread_rate = round(sum(1 for r in scoped if r.get("zero_spread") is True) / total, 6) if total else 0.0
        insufficient_sample_rate = (
            round(sum(1 for r in scoped if r.get("predicted_direction") == "insufficient") / total, 6) if total else None
        )
        if not scoped or len(trade_records) == 0 or actual_missing_rate >= 1.0:
            result_status = "unavailable"
        elif actual_missing_rate >= 0.3 or zero_spread_rate >= 0.2 or (insufficient_sample_rate or 0) >= 0.5:
            result_status = "partial"
        else:
            result_status = "available"
        rules = [str(r.get("selected_rule") or "") for r in scoped if r.get("selected_rule")]
        rows.append(
            {
                "province": province,
                "month": month,
                "start_date": dates[0] if dates else None,
                "end_date": dates[-1] if dates else None,
                "result_status": result_status,
                "total_pnl": round(sum(pnl_values), 6) if pnl_values else None,
                "direction_accuracy": direction_accuracy(scoped),
                "win_rate": win_rate(scoped),
                "trade_count": len(trade_records),
                "avg_pnl_per_trade": mean(pnl_values),
                "max_gain": round(max(pnl_values), 6) if pnl_values else None,
                "max_loss": round(min(pnl_values), 6) if pnl_values else None,
                "profit_factor": profit_factor(scoped),
                "insufficient_sample_rate": insufficient_sample_rate,
                "actual_missing_rate": actual_missing_rate,
                "zero_spread_rate": zero_spread_rate,
                "most_selected_rule": Counter(rules).most_common(1)[0][0] if rules else None,
            }
        )
    return rows


def metric_rows_by_timepoint(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for (timepoint,), scoped in sorted(group_records(records, ["timepoint"]).items()):
        pnl_values = [float(r["strategy_pnl"]) for r in scoped if r.get("strategy_pnl") is not None and r.get("predicted_direction") in {"positive", "negative"}]
        rules = [str(r.get("selected_rule") or "") for r in scoped if r.get("selected_rule")]
        rows.append(
            {
                "timepoint": timepoint,
                "total_pnl": round(sum(pnl_values), 6) if pnl_values else 0.0,
                "trade_count": len(pnl_values),
                "win_rate": win_rate(scoped),
                "avg_pnl": mean(pnl_values),
                "max_gain": round(max(pnl_values), 6) if pnl_values else None,
                "max_loss": round(min(pnl_values), 6) if pnl_values else None,
                "most_selected_rule": Counter(rules).most_common(1)[0][0] if rules else None,
                "actual_missing_rate": round(sum(1 for r in scoped if r.get("actual_missing") is True) / len(scoped), 6) if scoped else 1.0,
                "zero_spread_rate": round(sum(1 for r in scoped if r.get("zero_spread") is True) / len(scoped), 6) if scoped else 0.0,
            }
        )
    return rows


def metric_rows_by_rule(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for (rule_version, rule_source), scoped in sorted(group_records(records, ["selected_rule", "rule_source"]).items()):
        pnl_values = [float(r["strategy_pnl"]) for r in scoped if r.get("strategy_pnl") is not None and r.get("predicted_direction") in {"positive", "negative"}]
        rows.append(
            {
                "rule_version": rule_version,
                "rule_source": rule_source,
                "selected_count": len(scoped),
                "total_pnl": round(sum(pnl_values), 6) if pnl_values else 0.0,
                "win_rate": win_rate(scoped),
                "avg_pnl": mean(pnl_values),
                "max_gain": round(max(pnl_values), 6) if pnl_values else None,
                "max_loss": round(min(pnl_values), 6) if pnl_values else None,
                "actual_missing_rate": round(sum(1 for r in scoped if r.get("actual_missing") is True) / len(scoped), 6) if scoped else 1.0,
            }
        )
    return rows


def write_equity_curve(path: Path, province: str, daily_rows: list[dict[str, Any]], result_status: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    plt.figure(figsize=(10, 4.8))
    if daily_rows:
        xs = [row["date"] for row in daily_rows]
        ys = [float(row.get("cumulative_pnl") or 0.0) for row in daily_rows]
        plt.plot(xs, ys, color="#0f766e", linewidth=2, label="累计收益")
        step = max(1, len(xs) // 8)
        plt.xticks(xs[::step], rotation=30, ha="right")
    else:
        plt.text(0.5, 0.5, "无可用收益曲线数据", ha="center", va="center", transform=plt.gca().transAxes)
    plt.title(f"{province} 自动探索动态择优策略方向收益回测")
    plt.xlabel("日期")
    plt.ylabel("累计方向收益")
    if daily_rows:
        plt.legend()
    plt.grid(True, alpha=0.25)
    if result_status != "available":
        plt.figtext(0.01, 0.01, f"数据状态：{value_label('result_status', result_status)}，结果不完整", fontsize=9, color="#a16207")
    plt.tight_layout()
    plt.savefig(path, dpi=160)
    plt.close()


def write_province_summary_md(path: Path, summary: dict[str, Any], rule_reason_sample: str) -> None:
    warnings = summary.get("warnings") or []
    lines = [
        f"# {summary['province']} 自动探索动态择优策略方向收益回测",
        "",
        f"- 回测窗口：{summary['start_date']} 至 {summary['end_date']}",
        f"- 回测对象：{summary.get('strategy_name', STRATEGY_NAME)}",
        f"- 规则组合：{summary.get('rule_display_name', RULE_DISPLAY_NAME)}",
        f"- {field_label('result_status')}：{value_label('result_status', summary['result_status'])}（{summary['status_reason']}）",
        md_metric("mode", summary["mode"]),
        md_metric("pnl_mode", summary["pnl_mode"]),
        md_metric("total_pnl", summary["total_pnl"]),
        md_metric("trade_count", summary["trade_count"]),
        md_metric("direction_accuracy", summary.get("direction_accuracy")),
        md_metric("win_rate", summary["win_rate"]),
        md_metric("avg_pnl_per_trade", summary["avg_pnl_per_trade"]),
        md_metric("max_gain", summary["max_gain"]),
        md_metric("max_loss", summary["max_loss"]),
        md_metric("profit_factor", summary["profit_factor"]),
        md_metric("insufficient_sample_rate", summary["insufficient_sample_rate"]),
        md_metric("actual_missing_rate", summary["actual_missing_rate"]),
        md_metric("zero_spread_rate", summary["zero_spread_rate"]),
        md_metric("most_selected_rule", summary["most_selected_rule"]),
        "",
        "## 口径说明",
        "",
        f"- {STRATEGY_CAVEAT}",
        f"- {PNL_CAVEAT}",
        f"- {CURRENT_BEST_CAVEAT}",
    ]
    if summary["mode"] == "walk_forward":
        lines.append(f"- {WALK_FORWARD_CAVEAT}")
    lines.extend(
        [
            "- pnl_by_rule.csv 是规则贡献分析，用于解释自动探索过程中哪些规则被选中次数最多、贡献收益最高或拖累收益，不代表主回测对象是单条规则。",
        ]
    )
    if rule_reason_sample:
        lines.extend(["", "## 规则选择说明", "", rule_reason_sample])
    lines.extend(["", "## 风险提示", ""])
    if warnings:
        lines.extend([f"- {warning}" for warning in warnings])
    else:
        lines.append("- 暂无显著数据风险提示。")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_province(
    province: str,
    args: argparse.Namespace,
    output_root: Path,
) -> dict[str, Any]:
    slug = PROVINCE_SLUGS[province]
    province_dir = output_root / slug
    province_dir.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []

    if args.end_date:
        end = parse_date(args.end_date)
    else:
        found = find_available_end_date(province)
        if found is None:
            summary = summarize_records(province, [], args.start_date or "", "", args.mode, ["未找到可用真实日前/实时价格日期。"])
            write_json(province_dir / "summary.json", summary)
            write_province_summary_md(province_dir / "summary.md", summary, "")
            for filename, fields in [
                ("trade_records.csv", TRADE_FIELDS),
                ("daily_pnl.csv", DAILY_FIELDS),
                ("monthly_summary.csv", MONTHLY_FIELDS),
                ("pnl_by_timepoint.csv", TIMEPOINT_FIELDS),
                ("pnl_by_rule.csv", RULE_FIELDS),
            ]:
                write_csv(province_dir / filename, [], fields)
            write_equity_curve(province_dir / "equity_curve.png", province, [], "unavailable")
            summary["_monthly_rows"] = []
            return summary
        end = found
    start = parse_date(args.start_date) if args.start_date else subtract_months(end, 3)
    days = date_range(start, end)
    timepoints = choose_timepoints(args.timepoint)
    if not days:
        warnings.append("回测窗口为空。")

    rule_map = select_current_best_rules(province, date_text(end), timepoints, args.mode, warnings)
    rule_reason_sample = next((selection.reason for selection in rule_map.values() if selection.reason), "")
    history_days = date_range(start - timedelta(days=7), end)
    actuals_by_date = load_actuals_by_date(province, history_days, warnings)

    records: list[dict[str, Any]] = []
    for day in days:
        actuals = actuals_by_date.get(day) or {}
        grouped_timepoints: dict[tuple[str, str, str], list[str]] = defaultdict(list)
        grouped_rules: dict[tuple[str, str, str], RuleSelection] = {}
        for timepoint in timepoints:
            rule = rule_map.get(timepoint) or RuleSelection(DEFAULT_RULE, "default", "缺少时点推荐规则，回退默认规则。")
            key = (rule.selected_rule, rule.rule_source, rule.reason)
            grouped_timepoints[key].append(timepoint)
            grouped_rules[key] = rule

        for key, scoped_timepoints in grouped_timepoints.items():
            rule = grouped_rules[key]
            try:
                if str(rule.selected_rule or "").startswith("AUTO_"):
                    response, items_by_timepoint = query_auto_prediction_batch_from_cache(
                        province,
                        day,
                        scoped_timepoints,
                        rule,
                        actuals_by_date,
                    )
                else:
                    response, items_by_timepoint = query_prediction_batch(province, day, scoped_timepoints, rule)
            except Exception as exc:  # noqa: BLE001
                error = f"{type(exc).__name__}: {exc}"
                for timepoint in scoped_timepoints:
                    record = empty_record(province, day, timepoint, rule, actuals.get(timepoint), error)
                    records.append(record)
                warnings.append(f"{day} {','.join(scoped_timepoints)} 查询失败：{error}")
                continue
            for timepoint in scoped_timepoints:
                actual = actuals.get(timepoint)
                item = items_by_timepoint.get(timepoint, {})
                records.append(build_trade_record(province, day, timepoint, rule, response, item, actual))

    summary = summarize_records(province, records, date_text(start), date_text(end), args.mode, warnings)
    daily_rows = build_daily_pnl(records)
    monthly_rows = metric_rows_by_month(province, records)
    timepoint_rows = metric_rows_by_timepoint(records)
    rule_rows = metric_rows_by_rule(records)

    write_json(province_dir / "summary.json", summary)
    write_province_summary_md(province_dir / "summary.md", summary, rule_reason_sample)
    write_csv(province_dir / "trade_records.csv", records, TRADE_FIELDS)
    write_csv(province_dir / "daily_pnl.csv", daily_rows, DAILY_FIELDS)
    write_csv(province_dir / "monthly_summary.csv", monthly_rows, MONTHLY_FIELDS)
    write_csv(province_dir / "pnl_by_timepoint.csv", timepoint_rows, TIMEPOINT_FIELDS)
    write_csv(province_dir / "pnl_by_rule.csv", rule_rows, RULE_FIELDS)
    write_equity_curve(province_dir / "equity_curve.png", province, daily_rows, summary["result_status"])
    summary["_monthly_rows"] = monthly_rows
    return summary


def write_all_summary_csv(path: Path, summaries: list[dict[str, Any]]) -> None:
    rows = []
    for summary in summaries:
        rows.append(
            {
                "province": summary.get("province"),
                "result_status": summary.get("result_status"),
                "status_reason": summary.get("status_reason"),
                "strategy_name": summary.get("strategy_name"),
                "strategy_mode": summary.get("strategy_mode"),
                "backtest_mode": summary.get("backtest_mode"),
                "rule_display_name": summary.get("rule_display_name"),
                "total_pnl": summary.get("total_pnl"),
                "direction_accuracy": summary.get("direction_accuracy"),
                "win_rate": summary.get("win_rate"),
                "trade_count": summary.get("trade_count"),
                "avg_pnl_per_trade": summary.get("avg_pnl_per_trade"),
                "max_loss": summary.get("max_loss"),
                "profit_factor": summary.get("profit_factor"),
                "insufficient_sample_rate": summary.get("insufficient_sample_rate"),
                "actual_missing_rate": summary.get("actual_missing_rate"),
                "zero_spread_rate": summary.get("zero_spread_rate"),
                "most_selected_rule": summary.get("most_selected_rule"),
                "warning_summary": "；".join(summary.get("warnings") or []),
            }
        )
    write_csv(path, rows, ALL_SUMMARY_FIELDS)


def write_all_monthly_summary_csv(path: Path, summaries: list[dict[str, Any]]) -> None:
    rows = []
    for summary in summaries:
        rows.extend(summary.get("_monthly_rows") or [])
    write_csv(path, rows, MONTHLY_FIELDS)


def write_all_summary_md(path: Path, summaries: list[dict[str, Any]], args: argparse.Namespace) -> None:
    available = [s for s in summaries if s.get("result_status") == "available"]
    partial = [s for s in summaries if s.get("result_status") == "partial"]
    unavailable = [s for s in summaries if s.get("result_status") == "unavailable"]
    ranked = sorted(
        [s for s in summaries if s.get("total_pnl") is not None],
        key=lambda item: float(item.get("total_pnl") or 0.0),
        reverse=True,
    )
    start_dates = sorted({s.get("start_date") for s in summaries if s.get("start_date")})
    end_dates = sorted({s.get("end_date") for s in summaries if s.get("end_date")})
    lines = [
        "# 最近 3 个月多省份自动探索动态择优策略方向收益回测",
        "",
        f"- 回测窗口：{start_dates[0] if start_dates else '-'} 至 {end_dates[-1] if end_dates else '-'}",
        f"- 省份列表：{', '.join(s.get('province', '-') for s in summaries)}",
        f"- 回测对象：{STRATEGY_NAME}",
        f"- 规则组合：{RULE_DISPLAY_NAME}",
        f"- 模式：{value_label('mode', args.mode)}",
        f"- API 地址参数：{args.api_base}（本脚本优先复用本地 Python 函数，未新增后端接口）",
        f"- {STRATEGY_CAVEAT}",
        f"- {PNL_CAVEAT}",
        f"- 本次结果为一次性汇报用方向收益回看，不代表完整生产级交易收益回测。",
    ]
    if args.mode == "current_best":
        lines.append("- 当前模式使用当前可用最优规则进行历史表现回看，不是严格 walk-forward 回测。")
    if args.mode == "walk_forward":
        lines.append(f"- {WALK_FORWARD_CAVEAT}")

    lines.extend(["", "## 各省份可用状态", ""])
    for summary in summaries:
        lines.append(f"- {summary['province']}：{value_label('result_status', summary['result_status'])}，{summary['status_reason']}")

    lines.extend(["", "## 各省份核心结果", ""])
    for summary in summaries:
        lines.append(
            f"- {summary['province']}：{field_label('total_pnl')}={summary['total_pnl']}，{field_label('win_rate')}={summary['win_rate']}，"
            f"{field_label('direction_accuracy')}={summary.get('direction_accuracy')}，{field_label('trade_count')}={summary['trade_count']}，"
            f"{field_label('max_loss')}={summary['max_loss']}，{field_label('most_selected_rule')}={summary['most_selected_rule']}"
        )

    lines.extend(["", "## 表现较好的省份", ""])
    if ranked:
        for summary in ranked[:3]:
            lines.append(f"- {summary['province']}：{field_label('total_pnl')}={summary['total_pnl']}，状态={value_label('result_status', summary['result_status'])}")
    else:
        lines.append("- 暂无可排序收益结果。")

    lines.extend(["", "## 表现较弱或数据不可用的省份", ""])
    weak = [*partial, *unavailable]
    if weak:
        for summary in weak:
            lines.append(f"- {summary['province']}：{summary['status_reason']}")
    else:
        lines.append("- 暂无不可用或部分可用省份。")

    lines.extend(["", "## 主要风险提示", ""])
    warnings = []
    for summary in summaries:
        for warning in summary.get("warnings") or []:
            warnings.append(f"{summary['province']}：{warning}")
    if warnings:
        lines.extend(f"- {warning}" for warning in sorted(set(warnings)))
    else:
        lines.append("- 暂无显著数据风险提示。")

    lines.extend(
        [
            "",
            "## 口径限制",
            "",
            "- 本脚本不新增系统功能，不新增前端页面，不新增 API，不接入 LLM。",
            "- “当前最优规则回看”是使用当前可用自动探索推荐逻辑回看历史表现，不是严格逐日向前验证。",
            "- pnl_by_rule.csv 是规则贡献分析，用于解释自动探索过程中哪些规则被选中次数最多、贡献收益最高或亏损最大，不代表主回测对象是单条规则。",
            "- 当前收益不含申报量、交易约束、费用、滑点和真实结算规则。",
            "- 真实价格缺失不会填 0；缺失记录的“方向收益”为空。",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


TRADE_FIELDS = [
    "province",
    "target_date",
    "timepoint",
    "selected_rule",
    "rule_source",
    "prediction_mode",
    "prob_positive",
    "prob_negative",
    "direction_level",
    "predicted_direction",
    "actual_dayahead_price",
    "actual_realtime_price",
    "actual_spread",
    "actual_direction",
    "direction",
    "strategy_pnl",
    "is_profitable",
    "sample_count",
    "source",
    "fallback_reason",
    "actual_missing",
    "zero_spread",
    "diagnostics_summary",
]
DAILY_FIELDS = ["date", "daily_pnl", "cumulative_pnl", "trade_count", "win_rate", "actual_missing_count"]
MONTHLY_FIELDS = [
    "province",
    "month",
    "start_date",
    "end_date",
    "result_status",
    "total_pnl",
    "direction_accuracy",
    "win_rate",
    "trade_count",
    "avg_pnl_per_trade",
    "max_gain",
    "max_loss",
    "profit_factor",
    "insufficient_sample_rate",
    "actual_missing_rate",
    "zero_spread_rate",
    "most_selected_rule",
]
TIMEPOINT_FIELDS = [
    "timepoint",
    "total_pnl",
    "trade_count",
    "win_rate",
    "avg_pnl",
    "max_gain",
    "max_loss",
    "most_selected_rule",
    "actual_missing_rate",
    "zero_spread_rate",
]
RULE_FIELDS = [
    "rule_version",
    "rule_source",
    "selected_count",
    "total_pnl",
    "win_rate",
    "avg_pnl",
    "max_gain",
    "max_loss",
    "actual_missing_rate",
]
ALL_SUMMARY_FIELDS = [
    "province",
    "result_status",
    "status_reason",
    "strategy_name",
    "strategy_mode",
    "backtest_mode",
    "rule_display_name",
    "total_pnl",
    "direction_accuracy",
    "win_rate",
    "trade_count",
    "avg_pnl_per_trade",
    "max_loss",
    "profit_factor",
    "insufficient_sample_rate",
    "actual_missing_rate",
    "zero_spread_rate",
    "most_selected_rule",
    "warning_summary",
]


def main() -> int:
    args = parse_args()
    output_root = Path(args.output_dir)
    output_root.mkdir(parents=True, exist_ok=True)
    provinces = choose_provinces(args.province)
    summaries = []
    for province in provinces:
        print(f"[oneoff] running province={province}", flush=True)
        try:
            summary = run_province(province, args, output_root)
        except Exception as exc:  # noqa: BLE001
            slug = PROVINCE_SLUGS.get(province, province)
            province_dir = output_root / slug
            province_dir.mkdir(parents=True, exist_ok=True)
            warning = f"省份级任务异常：{type(exc).__name__}: {exc}"
            summary = summarize_records(
                province,
                [],
                args.start_date or "",
                args.end_date or "",
                args.mode,
                [warning, traceback.format_exc(limit=6)],
            )
            write_json(province_dir / "summary.json", summary)
            write_province_summary_md(province_dir / "summary.md", summary, "")
            for filename, fields in [
                ("trade_records.csv", TRADE_FIELDS),
                ("daily_pnl.csv", DAILY_FIELDS),
                ("monthly_summary.csv", MONTHLY_FIELDS),
                ("pnl_by_timepoint.csv", TIMEPOINT_FIELDS),
                ("pnl_by_rule.csv", RULE_FIELDS),
            ]:
                write_csv(province_dir / filename, [], fields)
            write_equity_curve(province_dir / "equity_curve.png", province, [], "unavailable")
            summary["_monthly_rows"] = []
        summaries.append(summary)
        print(
            f"[oneoff] done province={province} status={summary['result_status']} "
            f"trade_count={summary['trade_count']} total_pnl={summary['total_pnl']}",
            flush=True,
        )

    write_all_summary_csv(output_root / "all_provinces_summary.csv", summaries)
    write_all_monthly_summary_csv(output_root / "all_provinces_monthly_summary.csv", summaries)
    write_all_summary_md(output_root / "all_provinces_summary.md", summaries, args)
    print(f"[oneoff] output_dir={output_root}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
