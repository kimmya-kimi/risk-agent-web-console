from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any


HYPOTHESIS_STATUSES = {"proposed", "testing", "validated", "rejected"}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _count_cases(context: dict[str, Any], key: str) -> int:
    summary = context.get("summary_stats") or {}
    value = summary.get(key)
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _top_key(context: dict[str, Any], summary_key: str) -> str:
    summary = context.get("summary_stats") or {}
    bucket = summary.get(summary_key) or {}
    if not isinstance(bucket, dict) or not bucket:
        return ""
    return str(max(bucket.items(), key=lambda item: item[1])[0])


def _related_case_ids(context: dict[str, Any]) -> list[str]:
    cases = context.get("cases") or []
    return [str(case.get("record_id") or "") for case in cases if case.get("record_id")][:20]


def _evidence_from_context(context: dict[str, Any], fallback: list[str]) -> list[dict[str, Any]]:
    external = context.get("external_evidence") if isinstance(context.get("external_evidence"), dict) else {}
    evidence: list[dict[str, Any]] = []
    data_validation = external.get("data_validation") if isinstance(external.get("data_validation"), list) else []
    rules = external.get("rules") if isinstance(external.get("rules"), list) else []
    news = external.get("news") if isinstance(external.get("news"), list) else []

    for item in data_validation[:2]:
        if not isinstance(item, dict):
            continue
        evidence.append(
            {
                "evidence_type": "data_validation",
                "source_record_id": str(item.get("source_record_id") or ""),
                "source_title": str(item.get("source_title") or "归因上下文数据摘要"),
                "source_url": item.get("source_url"),
                "summary": str(item.get("summary") or ""),
                "related_factors": item.get("related_factors") if isinstance(item.get("related_factors"), list) else [],
                "support_level": str(item.get("support_level") or "medium"),
                "verified_status": str(item.get("verified_status") or "verified"),
            }
        )
    for item in rules[:1]:
        if not isinstance(item, dict):
            continue
        evidence.append(
            {
                "evidence_type": "rule",
                "source_record_id": str(item.get("rule_id") or ""),
                "source_title": str(item.get("title") or "市场规则记录"),
                "source_url": item.get("source_url"),
                "summary": str(item.get("content_summary") or ""),
                "related_factors": item.get("related_factors") if isinstance(item.get("related_factors"), list) else [],
                "support_level": "medium",
                "verified_status": str(item.get("verified_status") or "unverified"),
            }
        )
    for item in news[:1]:
        if not isinstance(item, dict):
            continue
        evidence.append(
            {
                "evidence_type": "news",
                "source_record_id": str(item.get("news_id") or ""),
                "source_title": str(item.get("title") or "新闻事件记录"),
                "source_url": item.get("source_url"),
                "summary": str(item.get("content_summary") or ""),
                "related_factors": item.get("related_factors") if isinstance(item.get("related_factors"), list) else [],
                "support_level": "weak",
                "verified_status": str(item.get("verified_status") or "unverified"),
            }
        )

    if not evidence:
        evidence.append(
            {
                "evidence_type": "data_validation",
                "source_record_id": str(context.get("context_id") or ""),
                "source_title": "归因上下文数据摘要",
                "source_url": None,
                "summary": "；".join(fallback[:3]) or "当前上下文证据不足，需要继续沉淀 ErrorCase、Backtest 和 Diagnostics。",
                "related_factors": [],
                "support_level": "weak",
                "verified_status": "verified",
            }
        )
    return evidence


def _experiment(
    hypothesis_id: str,
    reason: str,
    rule_patch: dict[str, Any],
    priority: str = "medium",
) -> dict[str, Any]:
    return {
        "suggestion_id": f"sug-{uuid.uuid4().hex[:16]}",
        "hypothesis_id": hypothesis_id,
        "source": "llm_attribution_stub",
        "reason": reason,
        "rule_patch": rule_patch,
        "priority": priority,
        "status": "proposed",
        "created_at": now_iso(),
        "tested_at": None,
        "result_summary": None,
    }


def _hypothesis(
    *,
    context: dict[str, Any],
    summary: str,
    main_driver: str,
    evidence: list[str],
    confidence: float,
    experiments: list[dict[str, Any]],
) -> dict[str, Any]:
    hypothesis_id = f"hyp-{uuid.uuid4().hex[:16]}"
    normalized_experiments = []
    for experiment in experiments:
        normalized_experiments.append(
            _experiment(
                hypothesis_id,
                experiment["reason"],
                experiment["rule_patch"],
                experiment.get("priority", "medium"),
            )
        )
    return {
        "hypothesis_id": hypothesis_id,
        "status": "proposed",
        "source": "llm_stub",
        "source_note": "当前未接入真实 LLM；该记录用于验证 AttributionHypothesis 数据契约。真实 LLM 接入后 source 应为 llm。",
        "summary": summary,
        "main_driver": main_driver,
        "supporting_evidence": evidence,
        "evidence": _evidence_from_context(context, evidence),
        "evidence_insufficient": False,
        "confidence": max(0.0, min(1.0, float(confidence))),
        "generated_at": now_iso(),
        "related_error_cases": _related_case_ids(context),
        "suggested_experiments": normalized_experiments,
    }


def generate_hypotheses_from_context(context: dict[str, Any]) -> list[dict[str, Any]]:
    hypotheses: list[dict[str, Any]] = []
    wrong_direction_count = _count_cases(context, "wrong_direction_count")
    sample_insufficient_count = _count_cases(context, "sample_insufficient_count")
    actual_missing_count = _count_cases(context, "actual_missing_count")
    top_rule = _top_key(context, "by_rule_version")
    top_timepoint = _top_key(context, "by_timepoint")
    case_count = int(context.get("case_count") or len(context.get("cases") or []))

    if wrong_direction_count > 0:
        hypotheses.append(
            _hypothesis(
                context=context,
                summary="价差延续或动量特征可能解释部分方向错误。",
                main_driver="spread_continuation",
                evidence=[
                    f"错误方向案例数：{wrong_direction_count}",
                    f"集中规则：{top_rule or '-'}",
                    f"集中时点：{top_timepoint or '-'}",
                ],
                confidence=0.62,
                experiments=[
                    {
                        "reason": "增加近7日同小时正价差占比作为候选因子，并与当前 baseline 规则对比 total_pnl、win_rate、profit_factor。",
                        "rule_patch": {
                            "add_features": ["last_7_days_same_hour_positive_ratio"],
                            "candidate_rule_id": "AUTO_last_7_days_same_hour_positive_ratio",
                            "validation_metrics": ["total_pnl", "win_rate", "profit_factor", "sample_coverage"],
                        },
                        "priority": "high",
                    },
                    {
                        "reason": "增加价差动量因子，验证动量变化是否改善强信号错误。",
                        "rule_patch": {
                            "add_features": ["spread_momentum"],
                            "candidate_rule_id": "AUTO_spread_momentum",
                            "validation_metrics": ["total_pnl", "win_rate", "profit_factor", "sample_coverage"],
                        },
                        "priority": "medium",
                    },
                ],
            )
        )

    if sample_insufficient_count > 0:
        hypotheses.append(
            _hypothesis(
                context=context,
                summary="样本筛选条件可能过严，导致部分时点无法形成可交易方向。",
                main_driver="sample_window_too_strict",
                evidence=[
                    f"样本不足案例数：{sample_insufficient_count}",
                    f"集中时点：{top_timepoint or '-'}",
                    "diagnostics 中 final_samples 偏低时应先通过 Harness 验证放宽策略。",
                ],
                confidence=0.58,
                experiments=[
                    {
                        "reason": "对样本不足时点测试放宽样本窗口，但只以回测收益和覆盖率改善为采纳依据。",
                        "rule_patch": {
                            "sample_window_patch": "relax_same_hour_or_recent_window",
                            "validation_metrics": ["sample_coverage", "total_pnl", "win_rate"],
                        },
                        "priority": "medium",
                    }
                ],
            )
        )

    if actual_missing_count > 0:
        hypotheses.append(
            _hypothesis(
                context=context,
                summary="真实价格缺失可能影响错误归因和收益验证，不应进入规则结论。",
                main_driver="actual_price_missing",
                evidence=[
                    f"真实结果缺失案例数：{actual_missing_count}",
                    "缺失价格不会填 0，也不会参与收益验证结论。",
                ],
                confidence=0.8,
                experiments=[
                    {
                        "reason": "先补齐实际日前/实时价格读取链路，再运行 Harness 验证；价格缺失时不做规则采纳。",
                        "rule_patch": {
                            "data_quality_gate": "require_actual_price_before_validation",
                            "validation_metrics": ["actual_missing_rate"],
                        },
                        "priority": "high",
                    }
                ],
            )
        )

    if not hypotheses:
        hypotheses.append(
            _hypothesis(
                context=context,
                summary="当前错误样本不足，无法提出高质量归因假设。",
                main_driver="insufficient_error_evidence",
                evidence=[f"归因上下文案例数：{case_count}", "需要更多 ErrorCase 后再进行假设生成。"],
                confidence=0.2,
                experiments=[
                    {
                        "reason": "继续沉淀 PredictionRecord、ActualOutcome 和 ErrorCase，暂不建议修改规则。",
                        "rule_patch": {
                            "action": "collect_more_cases",
                            "validation_metrics": ["case_count"],
                        },
                        "priority": "low",
                    }
                ],
            )
        )

    return hypotheses


def build_validation_result(
    *,
    hypothesis_id: str,
    tested_rule: str,
    baseline_rule: str,
    baseline_metrics: dict[str, Any],
    tested_metrics: dict[str, Any],
) -> dict[str, Any]:
    baseline_pnl = float(baseline_metrics.get("total_pnl") or 0.0)
    tested_pnl = float(tested_metrics.get("total_pnl") or 0.0)
    baseline_win_rate = float(baseline_metrics.get("win_rate") or 0.0)
    tested_win_rate = float(tested_metrics.get("win_rate") or 0.0)
    baseline_profit_factor = baseline_metrics.get("profit_factor")
    tested_profit_factor = tested_metrics.get("profit_factor")
    baseline_pf = 0.0 if baseline_profit_factor is None else float(baseline_profit_factor)
    tested_pf = 0.0 if tested_profit_factor is None else float(tested_profit_factor)
    delta_pnl = tested_pnl - baseline_pnl
    delta_win_rate = tested_win_rate - baseline_win_rate
    delta_profit_factor = tested_pf - baseline_pf
    validated = delta_pnl > 0 and (delta_win_rate >= 0 or delta_profit_factor >= 0)
    status = "validated" if validated else "rejected"
    return {
        "validation_id": f"val-{uuid.uuid4().hex[:16]}",
        "hypothesis_id": hypothesis_id,
        "status": status,
        "tested_rule": tested_rule,
        "baseline_rule": baseline_rule,
        "delta_pnl": round(delta_pnl, 6),
        "delta_win_rate": round(delta_win_rate, 6),
        "delta_profit_factor": round(delta_profit_factor, 6),
        "validation_summary": (
            "Harness + Backtest 验证通过，假设可沉淀为 validated_hypotheses。"
            if validated
            else "Harness + Backtest 未证明收益改善，假设被拒绝。"
        ),
        "validated_at": now_iso(),
        "baseline_metrics": baseline_metrics,
        "tested_metrics": tested_metrics,
    }
