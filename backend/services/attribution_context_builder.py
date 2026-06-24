from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from . import backtest_summary_builder, evidence_store, market_event_store, runtime_store


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _count_by(cases: list[dict[str, Any]], key: str) -> dict[str, int]:
    return dict(Counter(str(case.get(key) or "-") for case in cases))


def _parse_date(value: Any) -> datetime | None:
    if value in {None, ""}:
        return None
    try:
        return datetime.strptime(str(value).replace("/", "-")[:10], "%Y-%m-%d")
    except ValueError:
        return None


def _context_windows_by_province(error_cases: list[dict[str, Any]]) -> dict[str, tuple[str, str]]:
    buckets: dict[str, list[datetime]] = {}
    for case in error_cases:
        province = str(case.get("province") or "")
        target_date = _parse_date(case.get("target_date"))
        if not province or target_date is None:
            continue
        buckets.setdefault(province, []).append(target_date)
    windows: dict[str, tuple[str, str]] = {}
    for province, dates in buckets.items():
        start_date = min(dates) - timedelta(days=7)
        end_date = max(dates) + timedelta(days=7)
        windows[province] = (start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d"))
    return windows


def _candidate_factors(error_cases: list[dict[str, Any]]) -> list[str]:
    factors: set[str] = set()
    for case in error_cases:
        diagnostics = case.get("diagnostics") or {}
        joined = " ".join(
            [
                str(case.get("rule_version") or ""),
                " ".join(str(key) for key in diagnostics.keys()),
                " ".join(str(value) for value in diagnostics.values() if isinstance(value, str)),
            ]
        ).lower()
        if "renewable" in joined or "新能源" in joined:
            factors.add("renewable")
        if "bidding" in joined or "竞价" in joined:
            factors.add("bidding_space")
        if "weather" in joined or "ens" in joined or "气象" in joined:
            factors.add("weather")
        if "tie" in joined or "联络线" in joined:
            factors.add("tie_line")
        if "load" in joined or "负荷" in joined:
            factors.add("load")
    return sorted(factors)


def _market_events_for_cases(error_cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    factors = _candidate_factors(error_cases)
    events_by_id: dict[str, dict[str, Any]] = {}
    for province, (start_date, end_date) in _context_windows_by_province(error_cases).items():
        events = market_event_store.get_market_events_for_context(
            province,
            start_date,
            end_date,
            factors or None,
        )
        for event in events:
            event_id = str(event.get("event_id") or "")
            if not event_id:
                continue
            events_by_id[event_id] = {
                "event_id": event_id,
                "event_date": event.get("event_date"),
                "event_time": event.get("event_time"),
                "province": event.get("province"),
                "event_type": event.get("event_type"),
                "title": event.get("title"),
                "summary": event.get("summary"),
                "importance": event.get("importance"),
                "affected_factors": event.get("affected_factors") or [],
                "source_type": event.get("source_type"),
                "source_name": event.get("source_name"),
                "tags": event.get("tags") or [],
            }
    return sorted(
        events_by_id.values(),
        key=lambda item: (str(item.get("event_date") or ""), str(item.get("event_time") or "")),
        reverse=True,
    )


def _external_evidence_for_cases(
    error_cases: list[dict[str, Any]],
    backtest_summary: dict[str, Any],
    diagnostics_summary: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    factors = _candidate_factors(error_cases)
    rules_by_id: dict[str, dict[str, Any]] = {}
    news_by_id: dict[str, dict[str, Any]] = {}
    for province, (start_date, end_date) in _context_windows_by_province(error_cases).items():
        result = evidence_store.search_evidence(
            {
                "province": province,
                "start_date": start_date,
                "end_date": end_date,
                "factor": factors,
            }
        )
        for rule in result.get("rules") or []:
            rule_id = str(rule.get("rule_id") or "")
            if not rule_id:
                continue
            rules_by_id[rule_id] = {
                "rule_id": rule_id,
                "title": rule.get("title"),
                "province": rule.get("province"),
                "market_type": rule.get("market_type"),
                "publish_date": rule.get("publish_date"),
                "effective_date": rule.get("effective_date"),
                "source_name": rule.get("source_name"),
                "source_url": rule.get("source_url"),
                "source_type": rule.get("source_type"),
                "content_summary": rule.get("content_summary"),
                "key_clauses": rule.get("key_clauses") or [],
                "related_factors": rule.get("related_factors") or [],
                "tags": rule.get("tags") or [],
                "importance": rule.get("importance"),
                "verified_status": rule.get("verified_status"),
            }
        for item in result.get("news") or []:
            news_id = str(item.get("news_id") or "")
            if not news_id:
                continue
            news_by_id[news_id] = {
                "news_id": news_id,
                "title": item.get("title"),
                "province": item.get("province"),
                "market_type": item.get("market_type"),
                "event_date": item.get("event_date"),
                "publish_date": item.get("publish_date"),
                "source_name": item.get("source_name"),
                "source_url": item.get("source_url"),
                "source_type": item.get("source_type"),
                "content_summary": item.get("content_summary"),
                "event_type": item.get("event_type"),
                "related_factors": item.get("related_factors") or [],
                "tags": item.get("tags") or [],
                "importance": item.get("importance"),
                "verified_status": item.get("verified_status"),
            }
    data_validation = [
        {
            "evidence_type": "data_validation",
            "source_title": "方向收益回测摘要",
            "summary": (
                f"record_count={backtest_summary.get('record_count')}, "
                f"trade_count={backtest_summary.get('trade_count')}, "
                f"total_pnl={backtest_summary.get('total_pnl')}, "
                f"win_rate={backtest_summary.get('win_rate')}"
            ),
            "related_factors": factors,
            "support_level": "strong" if backtest_summary.get("trade_count") else "weak",
        },
        {
            "evidence_type": "diagnostics",
            "source_title": "样本筛选诊断摘要",
            "summary": (
                f"avg_sample_count={diagnostics_summary.get('avg_sample_count')}, "
                f"sample_window_modes={diagnostics_summary.get('sample_window_modes')}"
            ),
            "related_factors": factors,
            "support_level": "medium",
        },
    ]
    return {
        "rules": list(rules_by_id.values())[:30],
        "news": list(news_by_id.values())[:30],
        "data_validation": data_validation,
    }


def _actual_outcomes_for_cases(error_cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    all_outcomes = runtime_store.read_jsonl(runtime_store.ACTUAL_OUTCOMES)
    lookup: dict[tuple[str, str, str], dict[str, Any]] = {}
    for outcome in all_outcomes:
        key = (
            str(outcome.get("province") or ""),
            str(outcome.get("target_date") or ""),
            str(outcome.get("timepoint") or ""),
        )
        lookup[key] = outcome
    selected: dict[str, dict[str, Any]] = {}
    for case in error_cases:
        key = (
            str(case.get("province") or ""),
            str(case.get("target_date") or ""),
            str(case.get("timepoint") or ""),
        )
        outcome = lookup.get(key)
        if not outcome:
            continue
        outcome_id = str(outcome.get("outcome_id") or "|".join(key))
        selected[outcome_id] = {
            "outcome_id": outcome.get("outcome_id"),
            "province": outcome.get("province"),
            "target_date": outcome.get("target_date"),
            "timepoint": outcome.get("timepoint"),
            "dayahead_price": outcome.get("dayahead_price"),
            "realtime_price": outcome.get("realtime_price"),
            "actual_spread": outcome.get("actual_spread"),
            "actual_direction": outcome.get("actual_direction"),
            "settled_at": outcome.get("settled_at"),
        }
    return list(selected.values())[:30]


def build_attribution_context(error_cases: list[dict[str, Any]]) -> dict[str, Any]:
    compact_cases = []
    record_ids = {str(case.get("record_id") or "") for case in error_cases if case.get("record_id")}
    prediction_records = []
    for record_id in list(record_ids)[:30]:
        record = runtime_store.find_by_id(runtime_store.PREDICTION_RECORDS, "record_id", record_id)
        if record:
            prediction_records.append(record)
    for case in error_cases:
        diagnostics = case.get("diagnostics") or {}
        compact_cases.append(
            {
                "record_id": case.get("record_id"),
                "error_id": case.get("error_id"),
                "province": case.get("province"),
                "target_date": case.get("target_date"),
                "timepoint": case.get("timepoint"),
                "rule_version": case.get("rule_version"),
                "predicted_direction": case.get("predicted_direction"),
                "actual_direction": case.get("actual_direction"),
                "error_type": case.get("error_type"),
                "prob_positive": case.get("prob_positive"),
                "prob_negative": case.get("prob_negative"),
                "sample_count": case.get("sample_count", diagnostics.get("final_samples")),
                "diagnostics": diagnostics,
                "effective_sample_window": case.get("effective_sample_window"),
            }
        )
    error_types = Counter(str(case.get("error_type") or "unknown") for case in error_cases)
    diagnostics_summary = {
        "avg_sample_count": round(
            sum(int(case.get("sample_count") or 0) for case in error_cases) / len(error_cases),
            4,
        )
        if error_cases
        else 0,
        "fallback_reason_top": dict(Counter(str((case.get("diagnostics") or {}).get("fallback_reason") or "-") for case in error_cases).most_common(5)),
        "sample_window_modes": dict(Counter(str((case.get("diagnostics") or {}).get("sample_window_mode") or "-") for case in error_cases)),
    }
    backtest_summary = backtest_summary_builder.build_backtest_summary(prediction_records, error_cases)
    external_evidence = _external_evidence_for_cases(error_cases, backtest_summary, diagnostics_summary)
    harness_runs = runtime_store.read_recent(runtime_store.HARNESS_RUNS, limit=5)
    harness_summary = [
        {
            "harness_run_id": item.get("harness_run_id"),
            "province": item.get("province"),
            "target_date": item.get("target_date"),
            "timepoint": item.get("timepoint"),
            "recommended_rule": item.get("recommended_rule"),
            "selector_reason": item.get("selector_reason"),
            "source": item.get("source"),
            "is_demo_result": item.get("is_demo_result"),
        }
        for item in harness_runs
    ]
    by_province = _count_by(error_cases, "province")
    market_events = _market_events_for_cases(error_cases)
    actual_outcomes = _actual_outcomes_for_cases(error_cases)
    return {
        "context_id": f"ctx-{uuid.uuid4().hex[:16]}",
        "created_at": _now(),
        "case_count": len(error_cases),
        "prediction_records": prediction_records,
        "actual_outcomes": actual_outcomes,
        "error_cases": compact_cases,
        "cases": compact_cases,
        "diagnostics_summary": diagnostics_summary,
        "backtest_summary": backtest_summary,
        "harness_summary": harness_summary,
        "market_events": market_events,
        "external_evidence": external_evidence,
        "market_context": {
            "provinces": list(by_province),
            "market_event_count": len(market_events),
            "external_rule_count": len(external_evidence.get("rules") or []),
            "external_news_count": len(external_evidence.get("news") or []),
            "candidate_factors": _candidate_factors(error_cases),
            "note": "市场上下文和 external_evidence 只作为 LLM 事后归因证据，不参与在线概率计算，不直接修改规则。",
        },
        "summary_stats": {
            "wrong_direction_count": error_types.get("wrong_direction", 0) + error_types.get("false_strong_signal", 0),
            "sample_insufficient_count": error_types.get("sample_insufficient", 0),
            "actual_missing_count": error_types.get("actual_missing", 0),
            "by_province": by_province,
            "by_rule_version": _count_by(error_cases, "rule_version"),
            "by_timepoint": _count_by(error_cases, "timepoint"),
        },
    }
