from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _evidence_items(hypothesis: dict[str, Any]) -> list[dict[str, Any]]:
    evidence = hypothesis.get("evidence")
    if isinstance(evidence, list):
        return [item for item in evidence if isinstance(item, dict)]
    return []


def precheck_hypothesis_evidence(hypothesis: dict[str, Any]) -> dict[str, Any]:
    evidence = _evidence_items(hypothesis)
    if not evidence:
        return {
            "status": "invalid",
            "reason": "hypothesis 缺少 evidence，不能进入 Harness 验证。",
            "eligible_for_harness": False,
        }
    evidence_types = {str(item.get("evidence_type") or "") for item in evidence}
    verified_statuses = {str(item.get("verified_status") or "") for item in evidence if item.get("verified_status")}
    if verified_statuses and verified_statuses.issubset({"unverified"}):
        return {
            "status": "unverified_only",
            "reason": "evidence 全部未验证，只能作为弱证据，不能直接采纳。",
            "eligible_for_harness": False,
        }
    if evidence_types == {"news"}:
        return {
            "status": "weak",
            "reason": "只有新闻证据，缺少规则依据或数据验证依据，support_level 不得为 strong。",
            "eligible_for_harness": False,
        }
    if "data_validation" in evidence_types and evidence_types.intersection({"rule", "news", "backtest", "diagnostics"}):
        return {
            "status": "eligible_for_harness",
            "reason": "存在数据验证依据和规则/新闻/诊断依据，可进入 Harness + Backtest 验证。",
            "eligible_for_harness": True,
        }
    return {
        "status": "weak",
        "reason": "证据不完整，建议补充数据验证或规则依据后再验证。",
        "eligible_for_harness": False,
    }


def _safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def evaluate_validation_result(hypothesis: dict[str, Any], backtest_result: dict[str, Any]) -> dict[str, Any]:
    delta_total_pnl = _safe_float(backtest_result.get("delta_total_pnl") or backtest_result.get("delta_pnl"))
    delta_win_rate = _safe_float(backtest_result.get("delta_win_rate"))
    delta_profit_factor = _safe_float(backtest_result.get("delta_profit_factor"))
    delta_sample_coverage = _safe_float(backtest_result.get("delta_sample_coverage"))

    improves_profit = delta_total_pnl is not None and delta_total_pnl > 0
    improves_quality = (
        (delta_win_rate is not None and delta_win_rate >= 0)
        or (delta_profit_factor is not None and delta_profit_factor >= 0)
    )
    coverage_not_worse = delta_sample_coverage is None or delta_sample_coverage >= -0.05

    if improves_profit and improves_quality and coverage_not_worse:
        status = "validated"
        summary = "Harness + Backtest 显示收益改善且覆盖率未明显恶化，假设可标记为 validated。"
    elif delta_total_pnl is None and delta_win_rate is None and delta_profit_factor is None:
        status = "inconclusive"
        summary = "回测结果缺少关键增量指标，无法判断假设是否成立。"
    else:
        status = "rejected"
        summary = "Harness + Backtest 未证明收益改善，假设应标记为 rejected。"

    return {
        "hypothesis_id": hypothesis.get("hypothesis_id") or backtest_result.get("hypothesis_id") or "",
        "validation_status": status,
        "tested_rule": backtest_result.get("tested_rule") or "",
        "baseline_rule": backtest_result.get("baseline_rule") or "",
        "delta_total_pnl": delta_total_pnl,
        "delta_win_rate": delta_win_rate,
        "delta_profit_factor": delta_profit_factor,
        "delta_sample_coverage": delta_sample_coverage,
        "validation_summary": summary,
        "evidence_ids": [
            str(item.get("evidence_id") or "")
            for item in _evidence_items(hypothesis)
            if item.get("evidence_id")
        ],
        "created_at": _now(),
    }
