from __future__ import annotations

import copy
import hashlib
import json
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from . import risk_quantification, runtime_store


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RISK_QUERY_CACHE_TTL_SECONDS = 15 * 60
_LAST_LOGS: list[dict[str, str]] = []
_LAST_RESULTS: dict[str, dict[str, Any]] = {}
_RISK_QUERY_CACHE: dict[str, dict[str, Any]] = {}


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


def _reset_logs() -> None:
    _LAST_LOGS.clear()


def get_last_logs() -> list[dict[str, str]]:
    return list(_LAST_LOGS)


def _add_project_root() -> None:
    root = str(PROJECT_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)


def check_risk_engine_available() -> bool:
    _reset_logs()
    _add_project_root()
    try:
        from risk_skills.risk_query_skill import check_available

        ok = check_available()
        _LAST_LOGS.extend(__import__("risk_skills.risk_query_skill", fromlist=["get_last_logs"]).get_last_logs())
        _log("Risk Engine", "risk_skills 轻量检查通过" if ok else "risk_skills 轻量检查未通过", "done" if ok else "pending")
        return bool(ok)
    except Exception as exc:  # noqa: BLE001
        _log("Risk Engine", f"risk_skills 导入或检查失败：{type(exc).__name__}: {exc}", "pending")
        return False


def _diagnostics(reason: str = "", sample_count: int = 0) -> dict[str, Any]:
    return {
        "initial_samples": 0,
        "same_hour_samples": 0,
        "date_range_filtered_samples": 0,
        "holiday_filtered_samples": 0,
        "bidding_space_filtered_samples": 0,
        "renewable_filtered_samples": 0,
        "final_samples": sample_count,
        "positive_count": 0,
        "negative_count": 0,
        "neutral_count": 0,
        "valid_count": 0,
        "before_filter_count": 0,
        "base_sample_count": 0,
        "renewable_filter_applied": False,
        "after_renewable_sample_count": sample_count,
        "dropped_most_step": "",
        "fallback_triggered": True,
        "fallback_reason": reason,
        "fallback_detail": reason,
        "sample_quality_comment": "真实 Risk Skill 调用失败，当前使用后端 fallback 数据。",
        "sample_window_mode": "backend_fallback",
        "allowed_sample_months": [],
        "actual_history_days_loaded": 0,
        "actual_sample_count_before_filter": 0,
        "used_full_history": False,
    }


def _direction(prob_positive: float, prob_negative: float, sample_count: int) -> dict[str, Any]:
    diff = prob_positive - prob_negative
    if diff >= 0.30:
        level = "强正向"
    elif diff >= 0.10:
        level = "弱正向"
    elif diff > -0.10:
        level = "中性"
    elif diff > -0.30:
        level = "弱负向"
    else:
        level = "强负向"
    confidence = "高" if sample_count >= 50 and abs(diff) >= 0.30 else "中" if sample_count >= 30 and abs(diff) >= 0.10 else "低"
    action = {
        "强正向": "可偏积极",
        "弱正向": "谨慎积极",
        "中性": "观望",
        "弱负向": "谨慎保守",
        "强负向": "建议规避",
    }[level]
    return {
        "direction_level": level,
        "direction_advantage": round(abs(diff), 4),
        "confidence": confidence,
        "action_suggestion": action,
    }


def _fallback_item(params: dict[str, Any], reason: str, timepoint: str) -> dict[str, Any]:
    prob_positive = 0.5
    prob_negative = 0.5
    sample_count = 0
    fields = _direction(prob_positive, prob_negative, sample_count)
    return {
        "province": params.get("province") or "宁夏",
        "target_date": params.get("target_date"),
        "timepoint": timepoint,
        "prob_positive": prob_positive,
        "prob_negative": prob_negative,
        "probability_type": "historical_frequency",
        "sample_count": sample_count,
        "rule_version": _rule_for_timepoint(params, timepoint) or params.get("rule_version") or "auto",
        "fallback_triggered": True,
        "explain_text": f"真实 Risk Skill 调用失败，当前使用后端 fallback 数据。失败原因：{reason}",
        "diagnostics": _diagnostics(reason, sample_count),
        **fields,
    }


def _fallback_response(params: dict[str, Any], reason: str, source: str = "backend_fallback") -> dict[str, Any]:
    timepoint = str(params.get("timepoint") or "all")
    if timepoint.lower() in {"all", "全日"}:
        items = [_fallback_item(params, reason, "00:00")]
    else:
        items = [_fallback_item(params, reason, timepoint)]
    _log("Risk Engine", f"使用 backend fallback：{reason}", "pending")
    response = {
        "request_id": f"risk-fallback-{uuid.uuid4().hex[:10]}",
        "province": params.get("province") or "宁夏",
        "target_date": str(params.get("target_date") or ""),
        "rule_version": params.get("rule_version") or "auto",
        "selected_rule_version": params.get("rule_version") or "auto",
        "active_rule_mode": params.get("rule_mode") or "global_rule",
        "daily_explanation": "真实 Risk Skill 调用失败，当前为后端 fallback 数据。",
        "source": source,
        "status": "done",
        "task_id": None,
        "fallback_reason": reason,
        "probability_type": "historical_frequency",
        "effective_sample_window": None,
        "actual_history_days_loaded": 0,
        "actual_sample_count_before_filter": 0,
        "used_full_history": False,
        "fallback_detail": reason,
        "items": items,
        "logs": get_last_logs(),
    }
    return risk_quantification.enrich_risk_response(response)


def _is_all_day_query(params: dict[str, Any]) -> bool:
    return str(params.get("timepoint") or "all").strip().lower() in {"all", "全日"}


def _is_per_timepoint_best_query(params: dict[str, Any]) -> bool:
    return str(params.get("rule_mode") or "global_rule") == "per_timepoint_best"


def _timepoint_sequence() -> list[str]:
    return [f"{hour:02d}:00" for hour in range(24)]


def _normalize_timepoint(value: Any) -> str:
    text = str(value or "").strip()
    if text.lower() in {"all", "全日"}:
        return "all"
    try:
        hour = int(text.split(":", 1)[0])
        if 0 <= hour <= 23:
            return f"{hour:02d}:00"
    except (TypeError, ValueError):
        pass
    return text


def _rule_for_timepoint(params: dict[str, Any], timepoint: str) -> str:
    rules = params.get("per_timepoint_rules") or {}
    if not isinstance(rules, dict):
        return str(params.get("rule_version") or "auto")
    normalized_timepoint = _normalize_timepoint(timepoint)
    return str(
        rules.get(normalized_timepoint)
        or rules.get(timepoint)
        or params.get("rule_version")
        or "auto"
    )


def _risk_query_cache_key(params: dict[str, Any]) -> str:
    payload = {
        "province": params.get("province") or "宁夏",
        "target_date": str(params.get("target_date") or "").replace("/", "-"),
        "timepoint": "all" if _is_all_day_query(params) else str(params.get("timepoint") or ""),
        "rule_version": params.get("rule_version") or "auto",
        "rule_mode": params.get("rule_mode") or "global_rule",
        "per_timepoint_rules": params.get("per_timepoint_rules") or {},
        "sample_window_mode": params.get("sample_window_mode") or "online",
        "allowed_sample_months": params.get("allowed_sample_months") or [],
        "x": params.get("x", 1.0),
        "m": params.get("m", 0.95),
        "relax_filter": params.get("relax_filter", False),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _query_per_timepoint_best(params: dict[str, Any]) -> dict[str, Any]:
    from risk_skills.risk_query_skill import query_risk

    started = time.perf_counter()
    province = params.get("province") or "宁夏"
    target_date = str(params.get("target_date") or "")
    requested_timepoint = _normalize_timepoint(params.get("timepoint") or "all")
    timepoints = _timepoint_sequence() if requested_timepoint == "all" else [requested_timepoint]
    _log(
        "Risk Engine",
        f"进入分时点最优规则组合查询：timepoints={len(timepoints)} rule_count={len(params.get('per_timepoint_rules') or {})}",
        "running",
    )

    items: list[dict[str, Any]] = []
    nested_logs: list[dict[str, str]] = []
    sources: list[str] = []
    errors: list[str] = []
    for timepoint in timepoints:
        rule_version = _rule_for_timepoint(params, timepoint)
        single_params = {
            **params,
            "timepoint": timepoint,
            "rule_version": rule_version,
            "rule_mode": "global_rule",
            "per_timepoint_rules": {},
        }
        try:
            _log("Risk Engine", f"{timepoint} 使用 Harness 推荐规则 {rule_version} 调用 Risk Skill", "running")
            result = query_risk(single_params)
            sources.append(str(result.get("source") or "real"))
            nested_logs.extend(result.get("logs") or [])
            matched = None
            for item in result.get("items") or []:
                if _normalize_timepoint(item.get("timepoint")) == timepoint:
                    matched = copy.deepcopy(item)
                    break
            if not matched and result.get("items"):
                matched = copy.deepcopy(result["items"][0])
            if not matched:
                raise RuntimeError("Risk Skill 返回结果中没有时点数据")
            matched["timepoint"] = timepoint
            matched["rule_version"] = matched.get("rule_version") or rule_version
            items.append(matched)
        except Exception as exc:  # noqa: BLE001
            reason = f"{type(exc).__name__}: {exc}"
            errors.append(f"{timepoint} {rule_version}: {reason}")
            _log("Risk Engine", f"{timepoint} 分时点规则查询失败，使用该时点 fallback：{reason}", "pending")
            items.append(_fallback_item({**params, "rule_version": rule_version}, reason, timepoint))
            sources.append("backend_fallback")

    non_fallback = [source for source in sources if source != "backend_fallback"]
    non_empty = [item for item in items if int(item.get("sample_count") or 0) > 0]
    if not non_fallback:
        source = "backend_fallback"
    elif non_empty:
        source = "real"
    else:
        source = "real_empty"

    strong = [
        item["timepoint"]
        for item in items
        if item.get("direction_level") in {"强正向", "强负向"} and int(item.get("sample_count") or 0) > 0
    ]
    elapsed = time.perf_counter() - started
    _log("Risk Engine", f"分时点最优规则组合查询完成，耗时 {elapsed:.2f}s，source={source}")
    return {
        "request_id": f"risk-per-timepoint-{uuid.uuid4().hex[:12]}",
        "province": province,
        "target_date": target_date,
        "rule_version": "per_timepoint_best",
        "selected_rule_version": "per_timepoint_best",
        "active_rule_mode": "per_timepoint_best",
        "daily_explanation": (
            "当前主图使用分时点自动探索最优规则组合，24 个时点分别采用 Harness 推荐规则。"
            + (f"强方向信号主要集中在 {', '.join(strong[:6])}。" if strong else "当前未形成强方向信号。")
        ),
        "source": source,
        "status": "done",
        "task_id": None,
        "fallback_reason": "; ".join(errors[:6]),
        "probability_type": "historical_frequency",
        "effective_sample_window": {"mode": "per_timepoint_best", "rule_count": len(params.get("per_timepoint_rules") or {})},
        "actual_history_days_loaded": None,
        "actual_sample_count_before_filter": None,
        "used_full_history": False,
        "fallback_detail": "; ".join(errors),
        "items": items,
        "logs": [*_LAST_LOGS, *nested_logs],
    }


def _read_risk_query_cache(cache_key: str) -> dict[str, Any] | None:
    entry = _RISK_QUERY_CACHE.get(cache_key)
    if not entry:
        return None
    now = time.time()
    if now > float(entry["expires_at_epoch"]):
        _RISK_QUERY_CACHE.pop(cache_key, None)
        return None
    result = copy.deepcopy(entry["result"])
    result["source"] = "cached"
    result["cached_from_source"] = entry["source"]
    result["cached_at"] = entry["cached_at"]
    result["cache_ttl_seconds"] = RISK_QUERY_CACHE_TTL_SECONDS
    result["cache_age_seconds"] = round(now - float(entry["cached_at_epoch"]), 3)
    result["logs"] = [
        _log("Risk Query Cache", f"命中宁夏全日风险查询缓存 cache_key={cache_key}"),
        *result.get("logs", []),
    ]
    return result


def _store_risk_query_cache(cache_key: str, result: dict[str, Any]) -> None:
    if result.get("source") not in {"real", "real_empty", "real_unparsed"}:
        return
    now = time.time()
    _RISK_QUERY_CACHE[cache_key] = {
        "cached_at_epoch": now,
        "cached_at": datetime.fromtimestamp(now).isoformat(timespec="seconds"),
        "expires_at_epoch": now + RISK_QUERY_CACHE_TTL_SECONDS,
        "source": result.get("source") or "real",
        "result": copy.deepcopy(result),
    }


def query_risk_real(params: dict[str, Any]) -> dict[str, Any]:
    _reset_logs()
    _add_project_root()
    started = time.perf_counter()
    _log("Risk Engine", f"接收 /api/risk/query 参数：{params}", "running")
    if _is_per_timepoint_best_query(params):
        try:
            result = risk_quantification.enrich_risk_response(_query_per_timepoint_best(params))
            result["active_rule"] = params.get("active_rule") or "per_timepoint_best"
            result["active_rule_source"] = params.get("active_rule_source") or "harness"
            result["active_rule_mode"] = "per_timepoint_best"
            runtime_store.save_prediction_result(
                result,
                active_rule=params.get("active_rule") or "per_timepoint_best",
                active_rule_source=params.get("active_rule_source") or "harness",
            )
            return result
        except Exception as exc:  # noqa: BLE001
            elapsed = time.perf_counter() - started
            reason = f"{type(exc).__name__}: {exc}"
            _log("Risk Engine", f"分时点最优规则组合查询失败，耗时 {elapsed:.2f}s：{reason}", "pending")
            result = risk_quantification.enrich_risk_response(_fallback_response(params, reason))
            result["active_rule"] = params.get("active_rule") or "per_timepoint_best"
            result["active_rule_source"] = params.get("active_rule_source") or "harness"
            result["active_rule_mode"] = "per_timepoint_best"
            runtime_store.save_prediction_result(
                result,
                active_rule=params.get("active_rule") or "per_timepoint_best",
                active_rule_source=params.get("active_rule_source") or "harness",
            )
            return result

    cache_key = _risk_query_cache_key(params) if _is_all_day_query(params) and (params.get("province") or "宁夏") == "宁夏" else ""
    if cache_key:
        cached = _read_risk_query_cache(cache_key)
        if cached:
            cached = risk_quantification.enrich_risk_response(cached)
            cached["active_rule"] = params.get("active_rule") or params.get("rule_version")
            cached["active_rule_source"] = params.get("active_rule_source")
            cached["active_rule_mode"] = params.get("rule_mode") or "global_rule"
            runtime_store.save_prediction_result(
                cached,
                active_rule=params.get("active_rule") or params.get("rule_version"),
                active_rule_source=params.get("active_rule_source"),
            )
            return cached
    try:
        from risk_skills.risk_query_skill import get_last_logs as skill_logs
        from risk_skills.risk_query_skill import query_risk

        result = query_risk(params)
        elapsed = time.perf_counter() - started
        result = copy.deepcopy(result)
        if cache_key:
            result["cache_key"] = cache_key
            result["cache_ttl_seconds"] = RISK_QUERY_CACHE_TTL_SECONDS
            _store_risk_query_cache(cache_key, result)
        result["active_rule"] = params.get("active_rule") or params.get("rule_version")
        result["active_rule_source"] = params.get("active_rule_source")
        result["active_rule_mode"] = params.get("rule_mode") or "global_rule"
        result["logs"] = [
            *_LAST_LOGS,
            *result.get("logs", []),
            *skill_logs(),
            _log("Risk Engine", f"真实 Risk Skill 调用成功，耗时 {elapsed:.2f}s，source={result.get('source')}"),
        ]
        result = risk_quantification.enrich_risk_response(result)
        if result.get("task_id"):
            _LAST_RESULTS[result["task_id"]] = result
        runtime_store.save_prediction_result(
            result,
            active_rule=params.get("active_rule") or params.get("rule_version"),
            active_rule_source=params.get("active_rule_source"),
        )
        return result
    except Exception as exc:  # noqa: BLE001
        elapsed = time.perf_counter() - started
        reason = f"{type(exc).__name__}: {exc}"
        _log("Risk Engine", f"真实 Risk Skill 调用失败，耗时 {elapsed:.2f}s：{reason}", "pending")
        result = risk_quantification.enrich_risk_response(_fallback_response(params, reason))
        result["active_rule"] = params.get("active_rule") or params.get("rule_version")
        result["active_rule_source"] = params.get("active_rule_source")
        result["active_rule_mode"] = params.get("rule_mode") or "global_rule"
        runtime_store.save_prediction_result(
            result,
            active_rule=params.get("active_rule") or params.get("rule_version"),
            active_rule_source=params.get("active_rule_source"),
        )
        return result


def diagnose_risk_real(params: dict[str, Any]) -> dict[str, Any]:
    _reset_logs()
    _add_project_root()
    _log("Risk Engine", f"接收 /api/risk/diagnose 参数：{params}", "running")
    try:
        from risk_skills.risk_diagnostics_skill import diagnose_risk
        from risk_skills.risk_query_skill import get_last_logs as skill_logs

        result = diagnose_risk(params)
        result = copy.deepcopy(result)
        result["logs"] = [*_LAST_LOGS, *skill_logs(), _log("Risk Engine", f"真实诊断调用成功，source={result.get('source')}")]
        return result
    except Exception as exc:  # noqa: BLE001
        reason = f"{type(exc).__name__}: {exc}"
        _log("Risk Engine", f"真实诊断调用失败：{reason}", "pending")
        return {
            "province": params.get("province") or "宁夏",
            "target_date": str(params.get("target_date") or ""),
            "timepoint": str(params.get("timepoint") or ""),
            "source": "backend_fallback",
            "diagnostics": _diagnostics(reason, 0),
            "logs": get_last_logs(),
        }


def get_risk_task_result(task_id: str) -> dict[str, Any] | None:
    return _LAST_RESULTS.get(task_id)


def debug_risk_engine() -> dict[str, Any]:
    _add_project_root()
    can_import = False
    can_connect = False
    last_error = ""
    available_functions: list[str] = []
    try:
        import risk_skills.risk_query_skill as skill

        can_import = True
        available_functions = [name for name in dir(skill) if not name.startswith("_")]
        can_connect = bool(skill.check_available())
        last_error = skill.get_last_error()
    except Exception as exc:  # noqa: BLE001
        last_error = f"{type(exc).__name__}: {exc}"
    return {
        "risk_engine_root": str(PROJECT_ROOT),
        "run_risk_report_path": "database_direct:nx_risk_report_core",
        "can_import_risk_skills": can_import,
        "can_find_run_risk_report": can_connect,
        "available_functions": available_functions,
        "last_error": last_error,
        "source": "real" if can_connect else "backend_fallback",
        "logs": get_last_logs(),
    }


def debug_risk_query(params: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        result = query_risk_real(params)
        item = result["items"][0] if result.get("items") else {}
        return {
            "normalized_params": params,
            "call_mode": "function",
            "raw_result_type": type(result).__name__,
            "raw_result_keys": list(result.keys()),
            "raw_result_preview": str(item)[:1000],
            "error": result.get("fallback_reason", ""),
            "final_source": result.get("source"),
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "normalized_params": params,
            "call_mode": "fallback",
            "raw_result_type": "",
            "raw_result_keys": [],
            "raw_result_preview": "",
            "error": f"{type(exc).__name__}: {exc}",
            "final_source": "backend_fallback",
            "elapsed_seconds": round(time.perf_counter() - started, 3),
        }


def backtest_summary(params: dict[str, Any]) -> dict[str, Any]:
    return {
        "province": params.get("province") or "宁夏",
        "backtest_period": "recent_14_days",
        "rule_version": "Harness MVP",
        "total_direction_accuracy": 0.0,
        "strong_signal_accuracy": 0.0,
        "insufficient_sample_rate": 1.0,
        "calibration_trend": "等待 Harness 运行",
        "acceptance_status": "待验收",
        "rules_compared": 7,
        "source": "backend_fallback",
        "reason": "请运行 /api/harness/run 获取真实 Harness MVP 指标",
        "is_demo_result": False,
        "logs": get_last_logs(),
    }
