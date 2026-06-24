from __future__ import annotations

import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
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


TIMEPOINTS = [f"{hour:02d}:00" for hour in range(24)]
AUTO_RULE_VALUES = {
    "",
    "auto",
    "自动择优",
    "mixed",
    "per_timepoint_best",
    "auto_dynamic_selection",
    "自动探索动态择优策略",
    "分时点自动探索最优规则组合",
}
PNL_MODE = "direction_spread"


@dataclass(frozen=True)
class RuleSelection:
    selected_rule: str
    rule_source: str
    reason: str = ""


def _parse_date(value: str) -> date:
    return datetime.strptime(str(value or "").replace("/", "-"), "%Y-%m-%d").date()


def _date_text(value: date) -> str:
    return value.strftime("%Y-%m-%d")


def _date_range(start_date: str, end_date: str) -> list[str]:
    start = _parse_date(start_date)
    end = _parse_date(end_date)
    if start > end:
        return []
    days = []
    current = start
    while current <= end:
        days.append(_date_text(current))
        current += timedelta(days=1)
    return days


def _history_start(start_date: str) -> str:
    return _date_text(_parse_date(start_date) - timedelta(days=7))


def _choose_timepoints(value: Any) -> list[str]:
    text = str(value or "all").strip()
    if text.lower() in {"all", "全日"}:
        return TIMEPOINTS
    try:
        hour = int(text.split(":", 1)[0])
        if 0 <= hour <= 23:
            return [f"{hour:02d}:00"]
    except (TypeError, ValueError):
        pass
    return [text]


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _prediction_direction(item: dict[str, Any]) -> str:
    try:
        sample_count = int(item.get("sample_count") or 0)
    except (TypeError, ValueError):
        sample_count = 0
    if sample_count <= 0 or str(item.get("direction_level") or "") == "样本不足":
        return "insufficient"
    prob_positive = _safe_float(item.get("prob_positive"))
    prob_negative = _safe_float(item.get("prob_negative"))
    if prob_positive is None or prob_negative is None:
        return "insufficient"
    if prob_positive > prob_negative:
        return "positive"
    if prob_negative > prob_positive:
        return "negative"
    return "neutral"


def _direction_value(predicted_direction: str) -> int:
    if predicted_direction == "positive":
        return 1
    if predicted_direction == "negative":
        return -1
    return 0


def _actual_fields(actual: dict[str, Any] | None) -> dict[str, Any]:
    if not actual:
        return {
            "actual_dayahead_price": None,
            "actual_realtime_price": None,
            "actual_spread": None,
            "actual_direction": "missing",
            "actual_missing": True,
            "zero_spread": False,
        }
    dayahead = _safe_float(actual.get("dayahead_price"))
    realtime = _safe_float(actual.get("realtime_price"))
    spread = _safe_float(actual.get("spread"))
    if spread is None:
        spread = _safe_float(actual.get("actual_spread"))
    if spread is None and dayahead is not None and realtime is not None:
        spread = dayahead - realtime
    if dayahead is None or realtime is None or spread is None:
        return {
            "actual_dayahead_price": dayahead,
            "actual_realtime_price": realtime,
            "actual_spread": None,
            "actual_direction": "missing",
            "actual_missing": True,
            "zero_spread": False,
        }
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


def _strategy_pnl(predicted_direction: str, actual_spread: Any) -> tuple[float | None, bool | None, int]:
    spread = _safe_float(actual_spread)
    if spread is None:
        return None, None, 0
    direction = _direction_value(predicted_direction)
    if direction == 0:
        return 0.0, None, 0
    pnl = round(direction * spread, 6)
    return pnl, pnl > 0, direction


def _diagnostics_summary(item: dict[str, Any]) -> str:
    diagnostics = item.get("diagnostics") or {}
    parts = [
        f"final_samples={diagnostics.get('final_samples', item.get('sample_count', '-'))}",
        f"sample_window_mode={diagnostics.get('sample_window_mode', '-')}",
    ]
    fallback_reason = diagnostics.get("fallback_reason") or ""
    if fallback_reason:
        parts.append(f"fallback_reason={fallback_reason}")
    return "; ".join(str(part) for part in parts)


def _load_actuals(province: str, start_date: str, end_date: str, warnings: list[str]) -> dict[str, dict[str, dict[str, Any]]]:
    actuals: dict[str, dict[str, dict[str, Any]]] = {}
    for day in _date_range(_history_start(start_date), end_date):
        try:
            actuals[day] = actual_directions_for_date(day, province)
        except Exception as exc:  # noqa: BLE001
            actuals[day] = {}
            warnings.append(f"{day} 真实日前/实时价格读取失败：{type(exc).__name__}: {exc}")
    return actuals


def _select_auto_rules(province: str, end_date: str, timepoints: list[str], warnings: list[str]) -> dict[str, RuleSelection]:
    try:
        harness = run_harness(
            {
                "province": province,
                "target_date": end_date,
                "timepoint": "all" if len(timepoints) > 1 else timepoints[0],
                "backtest_window": "recent_14_days",
            }
        )
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"自动探索器不可用，回退 auto 规则：{type(exc).__name__}: {exc}")
        return {timepoint: RuleSelection("auto", "fallback", "自动探索器不可用，回退 auto。") for timepoint in timepoints}

    recommendations = harness.get("timepoint_best_rules") or harness.get("timepoint_recommendations") or []
    by_timepoint: dict[str, RuleSelection] = {}
    for item in recommendations:
        timepoint = str(item.get("timepoint") or "")
        rule_id = str(item.get("recommended_rule_id") or "").strip()
        if timepoint and rule_id:
            by_timepoint[timepoint] = RuleSelection(
                rule_id,
                "harness" if harness.get("source") == "real" else "fallback",
                str(item.get("reason") or harness.get("recommended_reason") or ""),
            )

    aggregate_rule = str(harness.get("recommended_rule_id") or harness.get("recommended_rule") or "auto").strip()
    aggregate_source = "harness" if harness.get("source") == "real" else "fallback"
    aggregate_reason = str(harness.get("recommended_reason") or harness.get("reason") or "")
    return {
        timepoint: by_timepoint.get(timepoint) or RuleSelection(aggregate_rule, aggregate_source, aggregate_reason)
        for timepoint in timepoints
    }


def _query_prediction_batch(
    province: str,
    target_date: str,
    timepoints: list[str],
    rule: RuleSelection,
    actuals_by_date: dict[str, dict[str, dict[str, Any]]],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    if str(rule.selected_rule or "").startswith("AUTO_"):
        candidate = _auto_candidate_from_rule_id(rule.selected_rule)
        params = {
            "province": province,
            "target_date": target_date,
            "rule_version": candidate["rule_id"],
        }
        items_by_timepoint = {}
        for timepoint in timepoints:
            features = _spread_history_features(actuals_by_date, target_date, timepoint)
            counts = _spread_history_counts(actuals_by_date, target_date, timepoint)
            items_by_timepoint[timepoint] = _auto_query_item(params, candidate, timepoint, features, counts)
        non_empty = sum(1 for item in items_by_timepoint.values() if int(item.get("sample_count") or 0) > 0)
        return {
            "province": province,
            "target_date": target_date,
            "rule_version": candidate["rule_id"],
            "source": "real" if non_empty else "real_empty",
            "fallback_reason": "" if non_empty else "近7日同小时价差历史为空，自动探索规则无法形成有效样本。",
        }, items_by_timepoint

    response = query_risk(
        {
            "province": province,
            "target_date": target_date,
            "timepoint": "all" if len(timepoints) > 1 else timepoints[0],
            "rule_version": rule.selected_rule,
            "active_rule": rule.selected_rule,
            "active_rule_source": "harness" if rule.rule_source == "harness" else "manual",
        }
    )
    items = response.get("items") or []
    return response, {str(item.get("timepoint") or ""): item for item in items if isinstance(item, dict)}


def _empty_record(
    province: str,
    target_date: str,
    timepoint: str,
    rule: RuleSelection,
    actual: dict[str, Any] | None,
    error: str,
    backtest_target: str,
    strategy_name: str,
) -> dict[str, Any]:
    fields = _actual_fields(actual)
    return {
        "province": province,
        "target_date": target_date,
        "timepoint": timepoint,
        "backtest_target": backtest_target,
        "strategy_name": strategy_name,
        "rule_mode": backtest_target,
        "selected_rule": rule.selected_rule,
        "rule_source": "fallback",
        "prediction_mode": backtest_target,
        "prob_positive": None,
        "prob_negative": None,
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


def _build_trade_record(
    province: str,
    target_date: str,
    timepoint: str,
    rule: RuleSelection,
    response: dict[str, Any],
    item: dict[str, Any],
    actual: dict[str, Any] | None,
    backtest_target: str,
    strategy_name: str,
) -> dict[str, Any]:
    predicted = _prediction_direction(item)
    fields = _actual_fields(actual)
    pnl, profitable, direction = _strategy_pnl(predicted, fields["actual_spread"])
    diagnostics = item.get("diagnostics") or {}
    return {
        "province": province,
        "target_date": target_date,
        "timepoint": timepoint,
        "backtest_target": backtest_target,
        "strategy_name": strategy_name,
        "rule_mode": backtest_target,
        "selected_rule": rule.selected_rule,
        "rule_source": rule.rule_source,
        "prediction_mode": backtest_target,
        "prob_positive": item.get("prob_positive"),
        "prob_negative": item.get("prob_negative"),
        "predicted_direction": predicted,
        **fields,
        "direction": direction,
        "strategy_pnl": pnl,
        "is_profitable": profitable,
        "sample_count": item.get("sample_count") or 0,
        "source": response.get("source") or item.get("source") or "",
        "fallback_reason": diagnostics.get("fallback_reason") or response.get("fallback_reason") or "",
        "diagnostics_summary": _diagnostics_summary(item),
    }


def _is_trade(record: dict[str, Any]) -> bool:
    return record.get("predicted_direction") in {"positive", "negative"} and record.get("strategy_pnl") is not None


def _win_rate(records: list[dict[str, Any]]) -> float | None:
    trades = [record for record in records if _is_trade(record)]
    if not trades:
        return None
    return round(sum(1 for record in trades if record.get("is_profitable") is True) / len(trades), 6)


def _direction_accuracy(records: list[dict[str, Any]]) -> float | None:
    trades = [
        record
        for record in records
        if _is_trade(record) and record.get("actual_direction") in {"positive", "negative"}
    ]
    if not trades:
        return None
    return round(sum(1 for record in trades if record.get("predicted_direction") == record.get("actual_direction")) / len(trades), 6)


def _profit_factor(pnl_values: list[float]) -> float | None:
    gains = [value for value in pnl_values if value > 0]
    losses = [value for value in pnl_values if value < 0]
    if not losses:
        return None
    return round(sum(gains) / abs(sum(losses)), 6)


def _actual_window(records: list[dict[str, Any]]) -> dict[str, str]:
    dates = sorted(
        {
            str(record.get("target_date") or "")
            for record in records
            if record.get("actual_missing") is False and record.get("strategy_pnl") is not None
        }
    )
    if not dates:
        return {"start_date": "", "end_date": ""}
    return {"start_date": dates[0], "end_date": dates[-1]}


def _status(records: list[dict[str, Any]]) -> str:
    if not records:
        return "unavailable"
    trade_count = len([record for record in records if _is_trade(record)])
    missing_rate = sum(1 for record in records if record.get("actual_missing") is True) / len(records)
    if trade_count == 0:
        return "unavailable"
    if missing_rate > 0 or any(record.get("source") in {"query_failed", "backend_fallback"} for record in records):
        return "partial"
    return "available"


def _summary(
    province: str,
    start_date: str,
    end_date: str,
    records: list[dict[str, Any]],
    backtest_target: str,
    strategy_name: str,
    rule_version: str,
) -> dict[str, Any]:
    total = len(records)
    trades = [record for record in records if _is_trade(record)]
    pnl_values = [float(record["strategy_pnl"]) for record in trades if record.get("strategy_pnl") is not None]
    actual_missing_count = sum(1 for record in records if record.get("actual_missing") is True)
    zero_spread_count = sum(1 for record in records if record.get("zero_spread") is True)
    insufficient_count = sum(1 for record in records if record.get("predicted_direction") == "insufficient")
    total_pnl = round(sum(pnl_values), 6) if pnl_values else None
    return {
        "province": province,
        "rule_version": "auto_dynamic_selection" if backtest_target == "auto_dynamic_selection" else rule_version,
        "strategy_name": strategy_name,
        "strategy_mode": backtest_target,
        "backtest_target": backtest_target,
        "backtest_mode": "current_best_replay",
        "pnl_mode": PNL_MODE,
        "rule_display_name": "分时点自动探索最优规则组合" if backtest_target == "auto_dynamic_selection" else f"指定规则回测：{rule_version}",
        "uses_per_timepoint_rules": backtest_target == "auto_dynamic_selection",
        "window": f"{start_date} 至 {end_date}",
        "requested_start_date": start_date,
        "requested_end_date": end_date,
        "actual_window": _actual_window(records),
        "record_count": total,
        "evaluated_count": total - actual_missing_count,
        "trade_count": len(trades),
        "correct_count": sum(1 for record in trades if record.get("predicted_direction") == record.get("actual_direction")),
        "wrong_count": sum(1 for record in trades if record.get("actual_direction") in {"positive", "negative"} and record.get("predicted_direction") != record.get("actual_direction")),
        "win_rate": _win_rate(records),
        "direction_accuracy": _direction_accuracy(records),
        "total_pnl": total_pnl,
        "avg_pnl_per_trade": round(total_pnl / len(trades), 6) if total_pnl is not None and trades else None,
        "max_gain": round(max(pnl_values), 6) if pnl_values else None,
        "max_loss": round(min(pnl_values), 6) if pnl_values else None,
        "profit_factor": _profit_factor(pnl_values),
        "insufficient_sample_rate": round(insufficient_count / total, 6) if total else None,
        "actual_missing_rate": round(actual_missing_count / total, 6) if total else None,
        "zero_spread_rate": round(zero_spread_count / total, 6) if total else None,
    }


def _rows_by_timepoint(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[str(record.get("timepoint") or "")].append(record)
    for timepoint, scoped in sorted(grouped.items()):
        trades = [record for record in scoped if _is_trade(record)]
        pnl_values = [float(record["strategy_pnl"]) for record in trades]
        rows.append(
            {
                "timepoint": timepoint,
                "total_pnl": round(sum(pnl_values), 6) if pnl_values else 0.0,
                "trade_count": len(trades),
                "win_rate": _win_rate(scoped),
                "avg_pnl": round(sum(pnl_values) / len(pnl_values), 6) if pnl_values else None,
                "max_gain": round(max(pnl_values), 6) if pnl_values else None,
                "max_loss": round(min(pnl_values), 6) if pnl_values else None,
                "actual_missing_rate": round(sum(1 for record in scoped if record.get("actual_missing") is True) / len(scoped), 6) if scoped else None,
            }
        )
    return rows


def _rows_by_rule(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[(str(record.get("selected_rule") or ""), str(record.get("rule_source") or ""))].append(record)
    for (rule_version, rule_source), scoped in sorted(grouped.items()):
        trades = [record for record in scoped if _is_trade(record)]
        pnl_values = [float(record["strategy_pnl"]) for record in trades]
        rows.append(
            {
                "rule_version": rule_version,
                "rule_source": rule_source,
                "selected_count": len(scoped),
                "total_pnl": round(sum(pnl_values), 6) if pnl_values else 0.0,
                "win_rate": _win_rate(scoped),
                "avg_pnl": round(sum(pnl_values) / len(pnl_values), 6) if pnl_values else None,
                "max_gain": round(max(pnl_values), 6) if pnl_values else None,
                "max_loss": round(min(pnl_values), 6) if pnl_values else None,
                "actual_missing_rate": round(sum(1 for record in scoped if record.get("actual_missing") is True) / len(scoped), 6) if scoped else None,
            }
        )
    return rows


def run_profit_backtest(params: dict[str, Any]) -> dict[str, Any]:
    province = str(params.get("province") or "宁夏")
    start_date = str(params.get("start_date") or "")
    end_date = str(params.get("end_date") or "")
    rule_version = str(params.get("rule_version") or "auto")
    timepoints = _choose_timepoints(params.get("timepoint") or "all")
    backtest_target = "auto_dynamic_selection" if rule_version in AUTO_RULE_VALUES else "single_rule"
    strategy_name = "自动探索动态择优策略" if backtest_target == "auto_dynamic_selection" else f"指定规则回测：{rule_version}"
    warnings: list[str] = []
    days = _date_range(start_date, end_date)
    actuals_by_date = _load_actuals(province, start_date, end_date, warnings)
    if backtest_target == "auto_dynamic_selection":
        rule_map = _select_auto_rules(province, end_date, timepoints, warnings)
    else:
        rule_map = {
            timepoint: RuleSelection(rule_version, "default", f"指定规则回测：{rule_version}")
            for timepoint in timepoints
        }

    records: list[dict[str, Any]] = []
    for day in days:
        actuals = actuals_by_date.get(day) or {}
        grouped: dict[tuple[str, str, str], list[str]] = defaultdict(list)
        selections: dict[tuple[str, str, str], RuleSelection] = {}
        for timepoint in timepoints:
            selection = rule_map.get(timepoint) or RuleSelection(rule_version, "default", "缺少规则选择，使用默认规则。")
            key = (selection.selected_rule, selection.rule_source, selection.reason)
            grouped[key].append(timepoint)
            selections[key] = selection
        for key, scoped_timepoints in grouped.items():
            selection = selections[key]
            try:
                response, items_by_timepoint = _query_prediction_batch(
                    province,
                    day,
                    scoped_timepoints,
                    selection,
                    actuals_by_date,
                )
            except Exception as exc:  # noqa: BLE001
                error = f"{type(exc).__name__}: {exc}"
                warnings.append(f"{day} {','.join(scoped_timepoints)} 查询失败：{error}")
                for timepoint in scoped_timepoints:
                    records.append(
                        _empty_record(province, day, timepoint, selection, actuals.get(timepoint), error, backtest_target, strategy_name)
                    )
                continue
            for timepoint in scoped_timepoints:
                records.append(
                    _build_trade_record(
                        province,
                        day,
                        timepoint,
                        selection,
                        response,
                        items_by_timepoint.get(timepoint, {}),
                        actuals.get(timepoint),
                        backtest_target,
                        strategy_name,
                    )
                )

    summary = _summary(province, start_date, end_date, records, backtest_target, strategy_name, rule_version)
    status = _status(records)
    actual_window = summary["actual_window"]
    if actual_window.get("start_date"):
        coverage_message = (
            f"选择窗口：{start_date} 至 {end_date}。实际可用窗口：{actual_window['start_date']} 至 {actual_window['end_date']}。"
            "部分日期因真实价格缺失、样本不足或规则不可用未计入有效交易次数。"
        )
    else:
        coverage_message = f"选择窗口：{start_date} 至 {end_date}。当前窗口内没有可计算真实价差收益的记录。"
    return {
        **summary,
        "status": status,
        "message": (
            "历史表现回看已完成。当前模式为 current_best_replay，不代表严格 walk-forward 交易回测。"
            if status != "unavailable"
            else "当前窗口无法形成有效收益回测结果，请检查真实价格、规则可用性或样本数量。"
        ),
        "source": "current_best_replay",
        "coverage_message": coverage_message,
        "warnings": warnings,
        "trade_records": records,
        "pnl_by_timepoint": _rows_by_timepoint(records),
        "pnl_by_rule": _rows_by_rule(records),
        "summary": summary,
    }
