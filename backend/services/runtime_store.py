from __future__ import annotations

import json
import os
import subprocess
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[2]
STORE_ROOT = Path(os.getenv("RUNTIME_STORE_DIR") or PROJECT_ROOT / "runtime_store")
_CASES_DIR = STORE_ROOT / "cases"
_LOCK = threading.RLock()

PREDICTION_RECORDS = "prediction_records.jsonl"
ACTUAL_OUTCOMES = "actual_outcomes.jsonl"
ERROR_CASES = "error_cases.jsonl"
ATTRIBUTION_CONTEXTS = "attribution_contexts.jsonl"
ATTRIBUTION_RUNS = "attribution_runs.jsonl"
ATTRIBUTION_HYPOTHESES = "attribution_hypotheses.jsonl"
EXPERIMENT_SUGGESTIONS = "experiment_suggestions.jsonl"
VALIDATION_RESULTS = "validation_results.jsonl"
VALIDATED_HYPOTHESES = "validated_hypotheses.jsonl"
HARNESS_RUNS = "harness_runs.jsonl"
FENGXIAOXIAN_MESSAGES = "fengxiaoxian_messages.jsonl"
FENGXIAOXIAN_LLM_TRACES = "fengxiaoxian_llm_traces.jsonl"
FENGXIAOXIAN_AGENT_TRACES = "fengxiaoxian_agent_traces.jsonl"


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def ensure_store() -> None:
    STORE_ROOT.mkdir(parents=True, exist_ok=True)
    _CASES_DIR.mkdir(parents=True, exist_ok=True)


def store_layout() -> dict[str, Any]:
    ensure_store()
    return {
        "root": str(STORE_ROOT),
        "jsonl_files": [
            PREDICTION_RECORDS,
            ACTUAL_OUTCOMES,
            ERROR_CASES,
            ATTRIBUTION_CONTEXTS,
            ATTRIBUTION_RUNS,
            ATTRIBUTION_HYPOTHESES,
            EXPERIMENT_SUGGESTIONS,
            VALIDATION_RESULTS,
            VALIDATED_HYPOTHESES,
            HARNESS_RUNS,
            FENGXIAOXIAN_MESSAGES,
            FENGXIAOXIAN_LLM_TRACES,
            FENGXIAOXIAN_AGENT_TRACES,
        ],
        "cases_dir": str(_CASES_DIR),
    }


def _path(filename: str) -> Path:
    ensure_store()
    return STORE_ROOT / filename


def append_jsonl(filename: str, record: dict[str, Any]) -> dict[str, Any]:
    ensure_store()
    with _LOCK:
        with _path(filename).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    return record


def read_jsonl(filename: str) -> list[dict[str, Any]]:
    path = _path(filename)
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    with _LOCK:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    records.append(value)
    return records


def read_recent(filename: str, *, limit: int = 50, filters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    filters = filters or {}
    records = read_jsonl(filename)
    for key, value in filters.items():
        if value in {None, ""}:
            continue
        records = [record for record in records if str(record.get(key) or "") == str(value)]
    return list(reversed(records))[: max(1, int(limit or 50))]


def find_by_id(filename: str, id_key: str, value: str) -> dict[str, Any] | None:
    if not value:
        return None
    for record in reversed(read_jsonl(filename)):
        if str(record.get(id_key) or "") == str(value):
            return record
    return None


def code_version() -> str | None:
    env_version = os.getenv("CODE_VERSION")
    if env_version:
        return env_version
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=PROJECT_ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=2,
        )
        return completed.stdout.strip() or None
    except Exception:
        return None


def _prediction_direction(item: dict[str, Any]) -> str | None:
    prob_positive = item.get("prob_positive")
    prob_negative = item.get("prob_negative")
    try:
        sample_count = int(item.get("sample_count") or 0)
    except (TypeError, ValueError):
        sample_count = 0
    if prob_positive is None or prob_negative is None:
        return "insufficient"
    if sample_count <= 0:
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


def build_prediction_record(
    result: dict[str, Any],
    item: dict[str, Any],
    *,
    active_rule: str | None = None,
    active_rule_source: str | None = None,
) -> dict[str, Any]:
    created_at = now_iso()
    source = result.get("source") or "backend_fallback"
    rule_version = item.get("rule_version") or result.get("selected_rule_version") or result.get("rule_version") or ""
    record = {
        "record_id": f"pred-{uuid.uuid4().hex[:16]}",
        "province": item.get("province") or result.get("province") or "",
        "target_date": item.get("target_date") or result.get("target_date") or "",
        "timepoint": item.get("timepoint") or "",
        "rule_version": rule_version,
        "source": source,
        "cached_from_source": result.get("cached_from_source"),
        "prob_positive": item.get("prob_positive"),
        "prob_negative": item.get("prob_negative"),
        "direction_level": item.get("direction_level") or "",
        "predicted_direction": _prediction_direction(item),
        "sample_count": int(item.get("sample_count") or 0),
        "confidence": item.get("confidence") or "",
        "action_suggestion": item.get("action_suggestion") or "",
        "diagnostics": item.get("diagnostics") or {},
        "effective_sample_window": result.get("effective_sample_window"),
        "probability_type": item.get("probability_type") or result.get("probability_type"),
        "active_rule": active_rule or result.get("active_rule") or rule_version,
        "active_rule_source": active_rule_source or result.get("active_rule_source"),
        "request_id": result.get("request_id"),
        "task_id": result.get("task_id"),
        "created_at": created_at,
        "code_version": code_version(),
    }
    return record


def save_prediction_result(
    result: dict[str, Any],
    *,
    active_rule: str | None = None,
    active_rule_source: str | None = None,
) -> list[dict[str, Any]]:
    if not result or result.get("source") in {"pending", "frontend_fallback", "mock"}:
        return []
    if result.get("status") not in {None, "done", "finished"}:
        return []
    items = result.get("items") or []
    if not isinstance(items, list):
        return []
    records = [
        build_prediction_record(
            result,
            item,
            active_rule=active_rule,
            active_rule_source=active_rule_source,
        )
        for item in items
        if isinstance(item, dict)
    ]
    with _LOCK:
        for record in records:
            append_jsonl(PREDICTION_RECORDS, record)
            _write_case_file(record["record_id"], "prediction.json", record)
    return records


def save_actual_outcome(outcome: dict[str, Any]) -> dict[str, Any]:
    if "outcome_id" not in outcome:
        outcome = {**outcome, "outcome_id": f"actual-{uuid.uuid4().hex[:16]}"}
    outcome.setdefault("created_at", now_iso())
    append_jsonl(ACTUAL_OUTCOMES, outcome)
    return outcome


def save_case_artifact(case_id: str, filename: str, payload: dict[str, Any]) -> None:
    _write_case_file(case_id, filename, payload)


def save_priority_case_bundle(
    prediction: dict[str, Any],
    actual_outcome: dict[str, Any],
    error_case: dict[str, Any],
    backtest_snapshot: dict[str, Any],
) -> str:
    case_id = f"case_{uuid.uuid4().hex[:16]}"
    _write_case_file(case_id, "prediction.json", prediction)
    _write_case_file(case_id, "actual_outcome.json", actual_outcome)
    _write_case_file(case_id, "error_case.json", error_case)
    _write_case_file(case_id, "backtest_snapshot.json", backtest_snapshot)
    return case_id


def save_error_case(error_case: dict[str, Any]) -> dict[str, Any]:
    if "error_id" not in error_case:
        error_case = {**error_case, "error_id": f"err-{uuid.uuid4().hex[:16]}"}
    error_case.setdefault("created_at", now_iso())
    append_jsonl(ERROR_CASES, error_case)
    case_id = error_case.get("record_id") or error_case["error_id"]
    _write_case_file(case_id, "error_case.json", error_case)
    return error_case


def save_attribution_context(context: dict[str, Any]) -> dict[str, Any]:
    append_jsonl(ATTRIBUTION_CONTEXTS, context)
    context_id = context.get("context_id")
    if context_id:
        _write_case_file(context_id, "attribution_context.json", context)
    return context


def save_attribution_run(run: dict[str, Any]) -> dict[str, Any]:
    append_jsonl(ATTRIBUTION_RUNS, run)
    context_id = run.get("context_id")
    if context_id:
        _write_case_file(context_id, "attribution_hypothesis_stub.json", run)
    return run


def save_attribution_hypothesis(hypothesis: dict[str, Any]) -> dict[str, Any]:
    hypothesis.setdefault("hypothesis_id", f"hyp-{uuid.uuid4().hex[:16]}")
    hypothesis.setdefault("status", "proposed")
    hypothesis.setdefault("generated_at", now_iso())
    append_jsonl(ATTRIBUTION_HYPOTHESES, hypothesis)
    for record_id in hypothesis.get("related_error_cases") or []:
        if record_id:
            _write_case_file(str(record_id), "attribution_hypothesis.json", hypothesis)
    return hypothesis


def save_experiment_suggestion(suggestion: dict[str, Any]) -> dict[str, Any]:
    suggestion.setdefault("suggestion_id", f"sug-{uuid.uuid4().hex[:16]}")
    suggestion.setdefault("status", "proposed")
    suggestion.setdefault("created_at", now_iso())
    append_jsonl(EXPERIMENT_SUGGESTIONS, suggestion)
    return suggestion


def save_validation_result(result: dict[str, Any]) -> dict[str, Any]:
    result.setdefault("validation_id", f"val-{uuid.uuid4().hex[:16]}")
    result.setdefault("validated_at", now_iso())
    append_jsonl(VALIDATION_RESULTS, result)
    if result.get("status") == "validated":
        append_jsonl(VALIDATED_HYPOTHESES, result)
    return result


def save_harness_run(result: dict[str, Any], params: dict[str, Any] | None = None) -> dict[str, Any]:
    params = params or result.get("params") or {}
    record = {
        "harness_run_id": f"harness-run-{uuid.uuid4().hex[:16]}",
        "province": params.get("province") or result.get("province") or "",
        "target_date": params.get("target_date") or result.get("target_date") or "",
        "timepoint": params.get("timepoint") or result.get("timepoint") or "",
        "candidate_rules": params.get("candidate_rules") or result.get("results") or [],
        "backtest_window": params.get("backtest_window") or "",
        "metrics": {
            "results": result.get("results") or [],
            "timepoint_best_rules": result.get("timepoint_best_rules") or result.get("timepoint_recommendations") or [],
            "progress": result.get("progress"),
            "status": result.get("status"),
        },
        "recommended_rule": result.get("recommended_rule_id") or result.get("recommended_rule"),
        "selector_reason": result.get("recommended_reason") or result.get("reason"),
        "source": result.get("source") or "backend_fallback",
        "is_demo_result": bool(result.get("is_demo_result", False)),
        "task_id": result.get("task_id"),
        "created_at": now_iso(),
    }
    append_jsonl(HARNESS_RUNS, record)
    return record


def save_fengxiaoxian_message(message: dict[str, Any]) -> dict[str, Any]:
    record = {
        "id": message.get("id") or f"fx-{uuid.uuid4().hex[:16]}",
        "session_id": message.get("session_id") or "",
        "page_context": message.get("page_context") or "",
        "province": message.get("province") or "",
        "date": message.get("date") or message.get("target_date") or "",
        "timepoint": message.get("timepoint") or "",
        "intent": message.get("intent") or "",
        "tool_used": message.get("tool_used") or "",
        "tool_status": message.get("tool_status") or "",
        "role": message.get("role") or "assistant",
        "content": message.get("content") or "",
        "answer_type": message.get("answer_type") or "",
        "evidence": message.get("evidence") or [],
        "created_at": message.get("created_at") or now_iso(),
    }
    append_jsonl(FENGXIAOXIAN_MESSAGES, record)
    return record


def save_fengxiaoxian_llm_trace(trace: dict[str, Any]) -> dict[str, Any]:
    record = {
        "trace_id": trace.get("trace_id") or f"fx-trace-{uuid.uuid4().hex[:16]}",
        "session_id": trace.get("session_id") or "",
        "user_message": trace.get("user_message") or "",
        "resolved_context": trace.get("resolved_context") or {},
        "selected_intent": trace.get("selected_intent") or "",
        "selected_tools": trace.get("selected_tools") or [],
        "tool_status": trace.get("tool_status") or "",
        "llm_called": bool(trace.get("llm_called")),
        "llm_prompt": trace.get("llm_prompt") or {},
        "llm_response": trace.get("llm_response") or {},
        "final_answer_source": trace.get("final_answer_source") or "",
        "llm_fallback_reason": trace.get("llm_fallback_reason"),
        "token_usage": trace.get("token_usage") or {},
        "created_at": trace.get("created_at") or now_iso(),
    }
    append_jsonl(FENGXIAOXIAN_LLM_TRACES, record)
    return record


def save_fengxiaoxian_agent_trace(trace: dict[str, Any]) -> dict[str, Any]:
    record = {
        "trace_id": trace.get("trace_id") or f"fx-agent-trace-{uuid.uuid4().hex[:16]}",
        "session_id": trace.get("session_id") or "",
        "user_message": trace.get("user_message") or "",
        "current_context": trace.get("current_context") or {},
        "llm_plan": trace.get("llm_plan") or {},
        "tools_called": trace.get("tools_called") or [],
        "tool_results_meta": trace.get("tool_results_meta") or {},
        "reflection_steps": trace.get("reflection_steps") or [],
        "validation_passed": bool(trace.get("validation_passed")),
        "llm_called": bool(trace.get("llm_called")),
        "final_answer_source": trace.get("final_answer_source") or "",
        "token_usage": trace.get("token_usage") or {},
        "created_at": trace.get("created_at") or now_iso(),
    }
    append_jsonl(FENGXIAOXIAN_AGENT_TRACES, record)
    return record


def list_fengxiaoxian_llm_traces(*, session_id: str | None = None, limit: int = 40) -> list[dict[str, Any]]:
    records = read_jsonl(FENGXIAOXIAN_LLM_TRACES)
    if session_id:
        records = [record for record in records if str(record.get("session_id") or "") == str(session_id)]
    return list(reversed(records))[: max(1, int(limit or 40))]


def list_fengxiaoxian_messages(*, session_id: str | None = None, limit: int = 40) -> list[dict[str, Any]]:
    records = read_jsonl(FENGXIAOXIAN_MESSAGES)
    if session_id:
        records = [record for record in records if str(record.get("session_id") or "") == str(session_id)]
    recent = list(reversed(records))[: max(1, int(limit or 40))]
    return list(reversed(recent))


def build_fengxiaoxian_short_memory(*, session_id: str | None = None, limit: int = 40) -> dict[str, Any]:
    messages = list_fengxiaoxian_messages(session_id=session_id, limit=limit)
    turns = []
    for message in messages:
        content = str(message.get("content") or "")
        turns.append(
            {
                "role": message.get("role") or "",
                "content": content[:500],
                "intent": message.get("intent") or "",
                "tool_used": message.get("tool_used") or "",
                "tool_status": message.get("tool_status") or "",
                "province": message.get("province") or "",
                "date": message.get("date") or "",
                "timepoint": message.get("timepoint") or "",
                "page_context": message.get("page_context") or "",
                "created_at": message.get("created_at") or "",
            }
        )

    last_business_context: dict[str, Any] = {}
    for message in reversed(messages):
        if message.get("role") != "user":
            continue
        if message.get("intent") in {"", "greeting", "unknown"} and not message.get("timepoint"):
            continue
        last_business_context = {
            "question": message.get("content") or "",
            "intent": message.get("intent") or "",
            "province": message.get("province") or "",
            "date": message.get("date") or "",
            "timepoint": message.get("timepoint") or "",
            "page_context": message.get("page_context") or "",
        }
        break

    return {
        "session_id": session_id or "",
        "message_count": len(turns),
        "turn_count": max(1, (len(turns) + 1) // 2) if turns else 0,
        "recent_turns": turns,
        "last_business_context": last_business_context,
        "memory_scope": "仅用于当前会话追问补全和回答组织，不参与概率计算、收益计算或规则修改。",
    }


def _write_case_file(case_id: str, filename: str, payload: dict[str, Any]) -> None:
    ensure_store()
    safe_id = str(case_id or f"case-{uuid.uuid4().hex[:12]}").replace("/", "_")
    case_dir = _CASES_DIR / safe_id
    case_dir.mkdir(parents=True, exist_ok=True)
    with (case_dir / filename).open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, default=str)


def list_prediction_records(*, province: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    return read_recent(PREDICTION_RECORDS, limit=limit, filters={"province": province})


def list_error_cases(*, province: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    return read_recent(ERROR_CASES, limit=limit, filters={"province": province})


def list_attribution_hypotheses(*, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    return read_recent(ATTRIBUTION_HYPOTHESES, limit=limit, filters={"status": status})


def list_validation_results(*, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    return read_recent(VALIDATION_RESULTS, limit=limit, filters={"status": status})


def filter_prediction_records(
    *,
    province: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    timepoint: str | None = None,
) -> list[dict[str, Any]]:
    records = read_jsonl(PREDICTION_RECORDS)
    out = []
    for record in records:
        date = str(record.get("target_date") or "")
        if province and str(record.get("province") or "") != province:
            continue
        if start_date and date < start_date:
            continue
        if end_date and date > end_date:
            continue
        if timepoint and str(record.get("timepoint") or "") != timepoint:
            continue
        out.append(record)
    return out


def filter_actual_outcomes(
    *,
    province: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    timepoint: str | None = None,
) -> list[dict[str, Any]]:
    records = read_jsonl(ACTUAL_OUTCOMES)
    out = []
    for record in records:
        date = str(record.get("target_date") or "")
        if province and str(record.get("province") or "") != province:
            continue
        if start_date and date < start_date:
            continue
        if end_date and date > end_date:
            continue
        if timepoint and str(record.get("timepoint") or "") != timepoint:
            continue
        out.append(record)
    return out


def filter_error_cases(
    *,
    province: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    timepoint: str | None = None,
    rule_version: str | None = None,
) -> list[dict[str, Any]]:
    records = read_jsonl(ERROR_CASES)
    out = []
    for record in records:
        date = str(record.get("target_date") or "")
        if province and str(record.get("province") or "") != province:
            continue
        if start_date and date < start_date:
            continue
        if end_date and date > end_date:
            continue
        if timepoint and str(record.get("timepoint") or "") != timepoint:
            continue
        if rule_version and str(record.get("rule_version") or "") != rule_version:
            continue
        out.append(record)
    return out


def get_error_cases_by_ids(ids: Iterable[str]) -> list[dict[str, Any]]:
    wanted = {str(item) for item in ids if str(item)}
    if not wanted:
        return []
    return [record for record in read_jsonl(ERROR_CASES) if str(record.get("error_id") or "") in wanted]


def list_actual_outcomes(*, province: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
    return read_recent(ACTUAL_OUTCOMES, limit=limit, filters={"province": province})
