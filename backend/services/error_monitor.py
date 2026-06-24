from __future__ import annotations

import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import runtime_store

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DYNAMIC_RULE_VALUES = {
    "",
    "auto",
    "自动择优",
    "mixed",
    "per_timepoint_best",
    "auto_dynamic_selection",
    "自动探索动态择优策略",
    "分时点自动探索最优规则组合",
}


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _add_project_root() -> None:
    root = str(PROJECT_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)


def get_actual_outcome(params: dict[str, Any]) -> dict[str, Any]:
    province = params.get("province") or ""
    target_date = str(params.get("target_date") or "")
    timepoint = str(params.get("timepoint") or "")
    outcome = {
        "outcome_id": f"actual-{uuid.uuid4().hex[:16]}",
        "province": province,
        "target_date": target_date,
        "timepoint": timepoint,
        "dayahead_price": None,
        "realtime_price": None,
        "actual_spread": None,
        "actual_direction": "missing",
        "settled_at": None,
        "created_at": _now(),
    }
    try:
        _add_project_root()
        from risk_skills.risk_query_skill import actual_direction

        actual = actual_direction({"province": province, "target_date": target_date, "timepoint": timepoint})
        dayahead = actual.get("dayahead_price")
        realtime = actual.get("realtime_price")
        spread = actual.get("spread")
        if spread is None:
            spread = actual.get("actual_spread")
        if spread is None and dayahead is not None and realtime is not None:
            spread = float(dayahead) - float(realtime)
        direction = actual.get("actual_direction") or "missing"
        if direction not in {"positive", "negative", "neutral"} and spread is not None:
            spread_float = float(spread)
            if spread_float > 0:
                direction = "positive"
            elif spread_float < 0:
                direction = "negative"
            else:
                direction = "neutral"
        return {
            **outcome,
            "dayahead_price": None if dayahead is None else float(dayahead),
            "realtime_price": None if realtime is None else float(realtime),
            "actual_spread": None if spread is None else float(spread),
            "actual_direction": direction if direction in {"positive", "negative", "neutral"} else "missing",
            "settled_at": actual.get("settled_at"),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            **outcome,
            "missing_reason": f"{type(exc).__name__}: {exc}",
        }


def _prediction_direction(record: dict[str, Any]) -> str | None:
    predicted = record.get("predicted_direction")
    if predicted in {"positive", "negative", "neutral", "insufficient"}:
        return str(predicted)
    try:
        sample_count = int(record.get("sample_count") or 0)
    except (TypeError, ValueError):
        sample_count = 0
    if sample_count <= 0:
        return "insufficient"
    prob_positive = record.get("prob_positive")
    prob_negative = record.get("prob_negative")
    if prob_positive is None or prob_negative is None:
        return "insufficient"
    try:
        pos = float(prob_positive)
        neg = float(prob_negative)
    except (TypeError, ValueError):
        return None
    if pos > neg:
        return "positive"
    if neg > pos:
        return "negative"
    return "neutral"


def _strategy_pnl(predicted: str | None, actual_spread: Any) -> tuple[float | None, bool | None]:
    if actual_spread is None:
        return None, None
    if predicted == "positive":
        direction = 1
    elif predicted == "negative":
        direction = -1
    else:
        return 0.0, None
    pnl = round(direction * float(actual_spread), 6)
    return pnl, pnl > 0


def _direction_value(predicted: str | None) -> int:
    if predicted == "positive":
        return 1
    if predicted == "negative":
        return -1
    return 0


def _loss_level(strategy_pnl: float | None) -> str | None:
    if strategy_pnl is None or strategy_pnl >= 0:
        return None
    loss = abs(strategy_pnl)
    if loss >= 200:
        return "large"
    if loss >= 50:
        return "medium"
    return "small"


def _case_should_persist(error_case: dict[str, Any]) -> bool:
    return error_case.get("error_type") in {"wrong_direction", "false_strong_signal"} or error_case.get("loss_level") == "large"


def evaluate_prediction_error(record: dict[str, Any], actual: dict[str, Any]) -> dict[str, Any]:
    predicted = _prediction_direction(record)
    actual_direction = actual.get("actual_direction") or "missing"
    is_correct: bool | None
    error_type: str | None

    if actual_direction == "missing":
        is_correct = None
        error_type = "actual_missing"
    elif predicted in {None, ""}:
        is_correct = None
        error_type = "not_actionable"
    elif predicted == "insufficient" or int(record.get("sample_count") or 0) <= 0:
        is_correct = None
        error_type = "sample_insufficient"
    elif predicted in {"positive", "negative"} and actual_direction in {"positive", "negative"} and predicted != actual_direction:
        is_correct = False
        error_type = "false_strong_signal" if record.get("direction_level") in {"强正向", "强负向"} else "wrong_direction"
    elif predicted == "neutral" or actual_direction == "neutral":
        is_correct = None
        error_type = "not_actionable"
    elif predicted == actual_direction:
        is_correct = True
        error_type = "unknown"
    else:
        is_correct = None
        error_type = "unknown"

    strategy_pnl, is_profitable = _strategy_pnl(predicted, actual.get("actual_spread"))
    loss_level = _loss_level(strategy_pnl)
    active_rule = str(record.get("active_rule") or "")
    dynamic_strategy = (
        active_rule in DYNAMIC_RULE_VALUES
        or str(record.get("active_rule_source") or "") == "harness"
        or str(record.get("rule_version") or "").startswith("AUTO_")
    )

    return {
        "error_id": f"err-{uuid.uuid4().hex[:16]}",
        "record_id": record.get("record_id") or "",
        "province": record.get("province") or "",
        "target_date": record.get("target_date") or "",
        "timepoint": record.get("timepoint") or "",
        "rule_version": record.get("rule_version") or "",
        "selected_rule": record.get("rule_version") or "",
        "rule_source": "harness" if str(record.get("active_rule_source") or "") == "harness" else "auto" if dynamic_strategy else "default",
        "prediction_mode": "auto_dynamic_selection" if dynamic_strategy else "global_rule",
        "source": record.get("source") or "",
        "predicted_direction": predicted,
        "actual_direction": actual_direction,
        "actual_dayahead_price": actual.get("dayahead_price"),
        "actual_realtime_price": actual.get("realtime_price"),
        "is_correct": is_correct,
        "error_type": error_type or "unknown",
        "actual_spread": actual.get("actual_spread"),
        "direction": _direction_value(predicted),
        "prob_positive": record.get("prob_positive"),
        "prob_negative": record.get("prob_negative"),
        "sample_count": record.get("sample_count"),
        "direction_level": record.get("direction_level"),
        "strategy_pnl": strategy_pnl,
        "is_profitable": is_profitable,
        "loss_level": loss_level,
        "effective_sample_window": record.get("effective_sample_window"),
        "diagnostics": record.get("diagnostics") or {},
        "created_at": _now(),
    }


def evaluate_monitor_window(params: dict[str, Any]) -> dict[str, Any]:
    province = params.get("province")
    start_date = str(params.get("start_date") or "")
    end_date = str(params.get("end_date") or "")
    timepoint = params.get("timepoint")
    rule_version = str(params.get("rule_version") or "")
    records = runtime_store.filter_prediction_records(
        province=province,
        start_date=start_date or None,
        end_date=end_date or None,
        timepoint=timepoint,
    )
    if rule_version and rule_version not in DYNAMIC_RULE_VALUES:
        records = [
            record
            for record in records
            if str(record.get("rule_version") or "") == rule_version
            or str(record.get("active_rule") or "") == rule_version
        ]
    outcomes = []
    error_cases = []
    for record in records:
        actual = get_actual_outcome(record)
        runtime_store.save_actual_outcome(actual)
        runtime_store.save_case_artifact(record.get("record_id") or actual["outcome_id"], "actual_outcome.json", actual)
        outcomes.append(actual)
        error_case = evaluate_prediction_error(record, actual)
        runtime_store.save_error_case(error_case)
        if _case_should_persist(error_case):
            backtest_snapshot = {
                "province": error_case.get("province"),
                "target_date": error_case.get("target_date"),
                "timepoint": error_case.get("timepoint"),
                "rule_version": error_case.get("rule_version"),
                "predicted_direction": error_case.get("predicted_direction"),
                "actual_direction": error_case.get("actual_direction"),
                "actual_spread": error_case.get("actual_spread"),
                "strategy_pnl": error_case.get("strategy_pnl"),
                "is_profitable": error_case.get("is_profitable"),
                "loss_level": error_case.get("loss_level"),
                "created_at": _now(),
            }
            runtime_store.save_priority_case_bundle(record, actual, error_case, backtest_snapshot)
        error_cases.append(error_case)
    return {
        "records_evaluated": len(records),
        "actual_outcomes": outcomes,
        "error_cases": error_cases,
    }
