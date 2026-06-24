from __future__ import annotations

from collections import Counter
from typing import Any


STRATEGY_NAME = "自动探索动态择优策略"
STRATEGY_MODE = "auto_dynamic_selection"
RULE_DISPLAY_NAME = "分时点自动探索最优规则组合"


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _date_window(records: list[dict[str, Any]]) -> str:
    dates = sorted({str(record.get("target_date") or "") for record in records if record.get("target_date")})
    if not dates:
        return ""
    if len(dates) == 1:
        return dates[0]
    return f"{dates[0]} 至 {dates[-1]}"


def _dominant_value(records: list[dict[str, Any]], key: str) -> str:
    values = [str(record.get(key) or "") for record in records if record.get(key)]
    if not values:
        return ""
    counts = Counter(values)
    if len(counts) == 1:
        return values[0]
    return "mixed"


def _verified_window(error_cases: list[dict[str, Any]]) -> tuple[str, str]:
    dates = sorted({str(case.get("target_date") or "") for case in error_cases if case.get("target_date")})
    if not dates:
        return "", ""
    return dates[0], dates[-1]


def _is_insufficient(record: dict[str, Any]) -> bool:
    try:
        sample_count = int(record.get("sample_count") or 0)
    except (TypeError, ValueError):
        sample_count = 0
    return sample_count <= 0 or record.get("predicted_direction") == "insufficient"


def build_backtest_summary(records: list[dict[str, Any]], error_cases: list[dict[str, Any]]) -> dict[str, Any]:
    record_count = len(records)
    error_by_record_id = {str(case.get("record_id") or ""): case for case in error_cases if case.get("record_id")}
    evaluated_cases = [error_by_record_id.get(str(record.get("record_id") or "")) for record in records]
    evaluated_cases = [case for case in evaluated_cases if isinstance(case, dict)]

    trade_cases = [
        case
        for case in evaluated_cases
        if case.get("predicted_direction") in {"positive", "negative"}
        and case.get("actual_direction") in {"positive", "negative"}
        and case.get("strategy_pnl") is not None
    ]
    trade_count = len(trade_cases)
    correct_count = sum(1 for case in trade_cases if case.get("is_correct") is True)
    wrong_count = sum(1 for case in trade_cases if case.get("is_correct") is False)
    profitable_count = sum(1 for case in trade_cases if case.get("is_profitable") is True)
    pnl_values = [_safe_float(case.get("strategy_pnl")) for case in trade_cases]
    gains = [value for value in pnl_values if value > 0]
    losses = [value for value in pnl_values if value < 0]
    total_pnl = round(sum(pnl_values), 6)

    strong_cases = [
        case
        for case in trade_cases
        if case.get("direction_level") in {"强正向", "强负向"}
    ]
    strong_correct = sum(1 for case in strong_cases if case.get("is_correct") is True)
    verified_start_date, verified_end_date = _verified_window(evaluated_cases)

    return {
        "province": _dominant_value(records, "province"),
        "rule_version": _dominant_value(records, "rule_version"),
        "strategy_name": STRATEGY_NAME,
        "strategy_mode": STRATEGY_MODE,
        "backtest_mode": "prediction_records",
        "rule_display_name": RULE_DISPLAY_NAME,
        "uses_per_timepoint_rules": True,
        "window": _date_window(records),
        "verified_start_date": verified_start_date,
        "verified_end_date": verified_end_date,
        "record_count": record_count,
        "evaluated_count": len(evaluated_cases),
        "trade_count": trade_count,
        "correct_count": correct_count,
        "wrong_count": wrong_count,
        "win_rate": round(profitable_count / trade_count, 6) if trade_count else None,
        "direction_accuracy": round(correct_count / trade_count, 6) if trade_count else None,
        "total_pnl": total_pnl if trade_count else None,
        "avg_pnl_per_trade": round(total_pnl / trade_count, 6) if trade_count else None,
        "max_gain": round(max(gains), 6) if gains else None,
        "max_loss": round(min(losses), 6) if losses else None,
        "profit_factor": round(sum(gains) / abs(sum(losses)), 6) if losses else None,
        "insufficient_sample_rate": round(
            sum(1 for record in records if _is_insufficient(record)) / record_count,
            6,
        )
        if record_count
        else None,
        "strong_signal_accuracy": round(strong_correct / len(strong_cases), 6) if strong_cases else None,
    }
