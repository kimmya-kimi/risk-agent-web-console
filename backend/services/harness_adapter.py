from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

from . import attribution_candidate_generator, attribution_hypothesis, runtime_store


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EXTERNAL_ROOT = PROJECT_ROOT.parent
CACHE_TTL_SECONDS = 15 * 60
_LAST_LOGS: list[dict[str, str]] = []
_TASK_LOCK = threading.RLock()
_TASK_EXECUTOR = ThreadPoolExecutor(max_workers=1)
_HARNESS_TASKS: dict[str, dict[str, Any]] = {}
_HARNESS_CACHE: dict[str, dict[str, Any]] = {}
_RUNNING_TASK_BY_CACHE_KEY: dict[str, str] = {}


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


def _candidate_roots() -> list[Path]:
    roots = []
    env_root = os.getenv("RISK_ENGINE_ROOT")
    if env_root:
        roots.append(Path(env_root).expanduser())
    roots.extend([PROJECT_ROOT, DEFAULT_EXTERNAL_ROOT])
    unique: list[Path] = []
    for root in roots:
        resolved = root.resolve()
        if resolved not in unique:
            unique.append(resolved)
    return unique


def _add_roots_to_path() -> None:
    for root in _candidate_roots():
        if root.exists() and str(root) not in sys.path:
            sys.path.insert(0, str(root))


def check_harness_available() -> bool:
    _reset_logs()
    try:
        _add_roots_to_path()
        from risk_skills.harness_skill import run_harness  # noqa: F401

        _log("Harness", "成功导入 risk_skills.harness_skill.run_harness")
        return True
    except Exception as exc:  # noqa: BLE001
        _log("Harness", f"真实 Harness Skill 未接入：{exc}", "pending")
        return False


def _fallback_results() -> list[dict[str, Any]]:
    return [
        {
            "rule_id": "A",
            "rule_name": "同月+节假日分开+竞价空间优先",
            "total_accuracy": 0.64,
            "strong_signal_accuracy": 0.71,
            "sample_coverage": 0.86,
            "insufficient_sample_rate": 0.12,
            "calibration_status": "基本单调",
            "score": 91.5,
            "recommend_status": "推荐",
        },
        {
            "rule_id": "B",
            "rule_name": "同季+竞价空间优先",
            "total_accuracy": 0.61,
            "strong_signal_accuracy": 0.66,
            "sample_coverage": 0.91,
            "insufficient_sample_rate": 0.08,
            "calibration_status": "局部波动",
            "score": 84.2,
            "recommend_status": "候选",
        },
        {
            "rule_id": "C",
            "rule_name": "近90天+竞价空间",
            "total_accuracy": 0.58,
            "strong_signal_accuracy": 0.63,
            "sample_coverage": 0.74,
            "insufficient_sample_rate": 0.19,
            "calibration_status": "趋势偏弱",
            "score": 76.8,
            "recommend_status": "候选",
        },
        {
            "rule_id": "D",
            "rule_name": "同月+新能源优先",
            "total_accuracy": 0.60,
            "strong_signal_accuracy": 0.64,
            "sample_coverage": 0.69,
            "insufficient_sample_rate": 0.23,
            "calibration_status": "样本不足",
            "score": 72.4,
            "recommend_status": "不推荐",
        },
        {
            "rule_id": "E1",
            "rule_name": "近90天+ENS气象相似-严格",
            "total_accuracy": 0.0,
            "strong_signal_accuracy": 0.0,
            "sample_coverage": 0.0,
            "insufficient_sample_rate": 1.0,
            "calibration_status": "等待真实运行",
            "score": 0.0,
            "recommend_status": "候选",
        },
        {
            "rule_id": "E2",
            "rule_name": "近90天+ENS气象相似-中等",
            "total_accuracy": 0.0,
            "strong_signal_accuracy": 0.0,
            "sample_coverage": 0.0,
            "insufficient_sample_rate": 1.0,
            "calibration_status": "等待真实运行",
            "score": 0.0,
            "recommend_status": "候选",
        },
        {
            "rule_id": "E3",
            "rule_name": "近90天+ENS气象相似-宽松",
            "total_accuracy": 0.0,
            "strong_signal_accuracy": 0.0,
            "sample_coverage": 0.0,
            "insufficient_sample_rate": 1.0,
            "calibration_status": "等待真实运行",
            "score": 0.0,
            "recommend_status": "候选",
        },
    ]


def _fallback_response(params: dict[str, Any], reason: str, status: str = "finished") -> dict[str, Any]:
    _log("Harness", f"使用 backend_fallback：{reason}", "pending")
    return {
        "task_id": f"harness-fallback-{uuid.uuid4().hex[:10]}",
        "status": status,
        "source": "backend_fallback",
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "params": params,
        "is_demo_result": True,
        "recommended_rule": "A",
        "recommended_rule_id": "A",
        "reason": reason,
        "recommended_reason": "当前为演示/降级结果，不代表真实 Harness。",
        "results": _fallback_results(),
        "progress": 1.0,
        "message": reason,
        "logs": get_last_logs(),
    }


def _normalize_params(params: dict[str, Any]) -> dict[str, Any]:
    candidate_rules = params.get("candidate_rules") or ["A", "B", "C", "D", "E1", "E2", "E3"]
    if isinstance(candidate_rules, str):
        candidate_rules = [item.strip() for item in candidate_rules.split(",") if item.strip()]
    experiment_suggestions = params.get("experiment_suggestions") if isinstance(params.get("experiment_suggestions"), list) else []
    experiment_candidate_rules = attribution_candidate_generator.candidate_rules_from_suggestions(
        experiment_suggestions,
        list(candidate_rules),
    )
    if experiment_candidate_rules:
        candidate_rules = experiment_candidate_rules
    timepoint = str(params.get("timepoint") or "12:00")
    if timepoint.lower() in {"all", "全日"}:
        timepoint = "all"
    return {
        "province": params.get("province") or "宁夏",
        "target_date": str(params.get("target_date") or datetime.now().strftime("%Y-%m-%d")).replace("/", "-"),
        "timepoint": timepoint,
        "backtest_window": params.get("backtest_window") or "recent_14_days",
        "candidate_rules": list(candidate_rules),
        "experiment_suggestions": experiment_suggestions,
        "experiment_metadata": attribution_candidate_generator.experiment_metadata_from_suggestions(experiment_suggestions),
    }


def _cache_key(params: dict[str, Any]) -> str:
    normalized = _normalize_params(params)
    payload = {
        "province": normalized["province"],
        "target_date": normalized["target_date"],
        "timepoint": normalized["timepoint"],
        "backtest_window": normalized["backtest_window"],
        "candidate_rules": sorted(normalized["candidate_rules"]),
        "experiment_suggestions": normalized.get("experiment_suggestions") or [],
    }
    return hashlib.sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _copy_result(result: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(result)


def _store_cache(cache_key: str, result: dict[str, Any]) -> None:
    if result.get("source") not in {"real", "backend_fallback"}:
        return
    now = time.time()
    _HARNESS_CACHE[cache_key] = {
        "cached_at_epoch": now,
        "cached_at": datetime.fromtimestamp(now).isoformat(timespec="seconds"),
        "expires_at_epoch": now + CACHE_TTL_SECONDS,
        "result": _copy_result(result),
    }


def _read_cache(cache_key: str) -> dict[str, Any] | None:
    entry = _HARNESS_CACHE.get(cache_key)
    if not entry:
        return None
    now = time.time()
    if now > float(entry["expires_at_epoch"]):
        _HARNESS_CACHE.pop(cache_key, None)
        return None
    result = _copy_result(entry["result"])
    result["source"] = "cached"
    result["cached_at"] = entry["cached_at"]
    result["cache_age_seconds"] = round(now - float(entry["cached_at_epoch"]), 3)
    return result


def _pending_response(params: dict[str, Any], task_id: str, cache_key: str, progress: float = 0.0) -> dict[str, Any]:
    return {
        "task_id": task_id,
        "status": "running",
        "source": "pending",
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "params": params,
        "is_demo_result": False,
        "recommended_rule": "",
        "recommended_rule_id": "",
        "reason": "真实 Harness 正在后台运行",
        "recommended_reason": "真实 Harness 正在后台运行",
        "results": [],
        "progress": progress,
        "message": "真实 Harness 正在后台运行",
        "cache_key": cache_key,
        "logs": get_task_logs(task_id),
    }


def _call_real_harness(params: dict[str, Any]) -> dict[str, Any]:
    _add_roots_to_path()
    from risk_skills.harness_skill import MissingActualDirectionError, run_harness

    try:
        return run_harness(params)
    except MissingActualDirectionError as exc:
        wrapped = MissingActualDirectionError(f"缺少真实价差读取入口，当前返回固定候选规则演示结果：{exc}")
        wrapped.logs = getattr(exc, "logs", [])
        raise wrapped from exc


def _finish_task(task_id: str, cache_key: str, params: dict[str, Any]) -> None:
    started = time.perf_counter()
    with _TASK_LOCK:
        task = _HARNESS_TASKS.get(task_id)
        if task:
            task["status"] = "running"
            task["progress"] = 0.1
            task["logs"].append(_log("Harness", "真实 Harness 后台任务开始", "running"))
    try:
        result = _call_real_harness(params)
        elapsed = time.perf_counter() - started
        result = _copy_result(result)
        result["task_id"] = task_id
        result["status"] = "finished"
        result["progress"] = 1.0
        result["message"] = result.get("message") or f"真实 Harness MVP 完成，耗时 {elapsed:.2f}s"
        result["logs"] = [
            _log("Harness", f"真实 Harness 后台任务完成，耗时 {elapsed:.2f}s，source={result.get('source')}"),
            *result.get("logs", []),
        ]
    except Exception as exc:  # noqa: BLE001
        elapsed = time.perf_counter() - started
        skill_logs = list(getattr(exc, "logs", []))
        _reset_logs()
        reason = str(exc)
        if "缺少真实价差读取入口" not in reason:
            reason = f"真实 Harness 执行失败，当前返回固定候选规则演示结果：{reason}"
        _log("Harness", f"真实 Harness 后台任务失败，耗时 {elapsed:.2f}s：{reason}", "pending")
        result = _fallback_response(params, reason, "finished")
        result["task_id"] = task_id
        result["logs"] = [
            result["logs"][0],
            *skill_logs,
            *result["logs"][1:],
        ] if result.get("logs") else skill_logs

    with _TASK_LOCK:
        runtime_store.save_harness_run(result, params)
        _save_validation_results_from_harness(result, params)
        _store_cache(cache_key, result)
        if task_id in _HARNESS_TASKS:
            _HARNESS_TASKS[task_id]["status"] = result["status"]
            _HARNESS_TASKS[task_id]["progress"] = result.get("progress", 1.0)
            _HARNESS_TASKS[task_id]["result"] = _copy_result(result)
            _HARNESS_TASKS[task_id]["logs"] = result.get("logs", [])
        _RUNNING_TASK_BY_CACHE_KEY.pop(cache_key, None)


def _metric_by_rule(results: list[dict[str, Any]], rule_id: str) -> dict[str, Any]:
    for item in results:
        if str(item.get("rule_id") or "") == str(rule_id):
            return item
    return {}


def _best_available_baseline(results: list[dict[str, Any]], tested_rule: str) -> dict[str, Any]:
    candidates = [
        item
        for item in results
        if isinstance(item, dict) and str(item.get("rule_id") or "") != str(tested_rule)
    ]
    if not candidates:
        return {}
    return sorted(
        candidates,
        key=lambda item: float(item.get("score") or item.get("profit_score") or item.get("total_accuracy") or 0),
        reverse=True,
    )[0]


def _save_validation_results_from_harness(result: dict[str, Any], params: dict[str, Any]) -> None:
    metadata = params.get("experiment_metadata") or []
    results = result.get("results") or []
    if not isinstance(metadata, list) or not isinstance(results, list):
        return
    for item in metadata:
        if not isinstance(item, dict) or not item.get("hypothesis_id"):
            continue
        tested_rule = str(item.get("tested_rule") or "")
        baseline_rule = str(item.get("baseline_rule") or "A")
        tested_metrics = _metric_by_rule(results, tested_rule)
        baseline_metrics = _metric_by_rule(results, baseline_rule)
        if not tested_metrics:
            runtime_store.save_validation_result(
                {
                    "validation_id": f"val-{uuid.uuid4().hex[:16]}",
                    "hypothesis_id": str(item["hypothesis_id"]),
                    "suggestion_id": item.get("suggestion_id") or "",
                    "status": "rejected",
                    "tested_rule": tested_rule,
                    "baseline_rule": baseline_rule,
                    "delta_pnl": 0.0,
                    "delta_win_rate": 0.0,
                    "delta_profit_factor": 0.0,
                    "validation_summary": "Harness 自动验证 ExperimentSuggestion 后生成。候选规则未进入本次 Harness 输出结果，未产生可验证指标，假设暂不采纳。",
                    "validated_at": attribution_hypothesis.now_iso(),
                    "baseline_metrics": baseline_metrics or {},
                    "tested_metrics": {},
                    "baseline_resolution": "not_evaluated_because_tested_rule_missing",
                }
            )
            continue
        baseline_resolution = "explicit"
        if not baseline_metrics:
            baseline_metrics = _best_available_baseline(results, tested_rule)
            baseline_rule = str(baseline_metrics.get("rule_id") or baseline_rule)
            baseline_resolution = "best_available_when_explicit_baseline_missing"
        if not baseline_metrics:
            continue
        validation = attribution_hypothesis.build_validation_result(
            hypothesis_id=str(item["hypothesis_id"]),
            tested_rule=tested_rule,
            baseline_rule=baseline_rule,
            baseline_metrics={
                "total_pnl": baseline_metrics.get("profit_score") or baseline_metrics.get("total_accuracy") or 0,
                "win_rate": baseline_metrics.get("total_accuracy") or 0,
                "profit_factor": baseline_metrics.get("score") or 0,
                "sample_coverage": baseline_metrics.get("sample_coverage") or 0,
            },
            tested_metrics={
                "total_pnl": tested_metrics.get("profit_score") or tested_metrics.get("total_accuracy") or 0,
                "win_rate": tested_metrics.get("total_accuracy") or 0,
                "profit_factor": tested_metrics.get("score") or 0,
                "sample_coverage": tested_metrics.get("sample_coverage") or 0,
            },
        )
        validation["suggestion_id"] = item.get("suggestion_id") or ""
        validation["baseline_resolution"] = baseline_resolution
        validation["validation_summary"] = (
            "Harness 自动验证 ExperimentSuggestion 后生成。"
            + validation.get("validation_summary", "")
        )
        runtime_store.save_validation_result(validation)


def get_task_logs(task_id: str) -> list[dict[str, str]]:
    with _TASK_LOCK:
        task = _HARNESS_TASKS.get(task_id)
        if task:
            return list(task.get("logs", []))
    return get_last_logs()


def get_harness_task_result(task_id: str) -> dict[str, Any] | None:
    with _TASK_LOCK:
        task = _HARNESS_TASKS.get(task_id)
        if not task:
            return None
        if task.get("result"):
            return _copy_result(task["result"])
        return _pending_response(task["params"], task_id, task["cache_key"], float(task.get("progress", 0.1)))


def get_cached_harness_result(params: dict[str, Any]) -> dict[str, Any] | None:
    normalized = _normalize_params(params)
    cache_key = _cache_key(normalized)
    with _TASK_LOCK:
        return _read_cache(cache_key)


def run_harness_real(params: dict[str, Any]) -> dict[str, Any]:
    _reset_logs()
    normalized = _normalize_params(params)
    cache_key = _cache_key(normalized)
    with _TASK_LOCK:
        cached = _read_cache(cache_key)
        if cached:
            cached["status"] = "finished"
            cached["logs"] = [
                _log("Harness Cache", f"命中 Harness 缓存 cache_key={cache_key}"),
                *cached.get("logs", []),
            ]
            return cached
        running_task_id = _RUNNING_TASK_BY_CACHE_KEY.get(cache_key)
        if running_task_id and running_task_id in _HARNESS_TASKS:
            return _pending_response(normalized, running_task_id, cache_key, float(_HARNESS_TASKS[running_task_id].get("progress", 0.1)))

        task_id = f"harness-task-{uuid.uuid4().hex[:12]}"
        _RUNNING_TASK_BY_CACHE_KEY[cache_key] = task_id
        _HARNESS_TASKS[task_id] = {
            "task_id": task_id,
            "cache_key": cache_key,
            "params": normalized,
            "status": "queued",
            "progress": 0.0,
            "logs": [_log("Harness", f"创建 Harness 后台任务 task_id={task_id}, cache_key={cache_key}")],
            "result": None,
        }

    _TASK_EXECUTOR.submit(_finish_task, task_id, cache_key, normalized)
    return _pending_response(normalized, task_id, cache_key, 0.0)
