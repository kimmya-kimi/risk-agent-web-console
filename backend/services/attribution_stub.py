from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from . import attribution_llm
from .attribution_hypothesis import generate_hypotheses_from_context


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def generate_hypothesis_stub(context: dict[str, Any]) -> dict[str, Any]:
    hypotheses = generate_hypotheses_from_context(context)
    market_event_count = len(context.get("market_events") or [])
    experiment_suggestions = [
        experiment
        for hypothesis in hypotheses
        for experiment in hypothesis.get("suggested_experiments", [])
    ]
    return {
        "run_id": f"hyp-run-{context.get('context_id') or 'manual'}",
        "source": "stub",
        "status": "fallback",
        "llm_status": "not_connected",
        "llm_fallback_reason": "LLM 环境变量未配置",
        "message": "LLM 事后归因尚未接入。当前 Attribution Context 已包含 ErrorCase、BacktestSummary、Diagnostics、Market Events 和 external_evidence，后续 LLM 将基于这些证据提出可验证归因假设。",
        "context_id": context.get("context_id") or "",
        "created_at": _now(),
        "market_event_count": market_event_count,
        "hypotheses": hypotheses,
        "experiment_suggestions": experiment_suggestions,
        "suggested_experiments": experiment_suggestions,
        "validation_required": True,
    }


def generate_hypotheses(context: dict[str, Any]) -> dict[str, Any]:
    try:
        return attribution_llm.generate_hypotheses(context)
    except Exception as exc:  # noqa: BLE001
        result = generate_hypothesis_stub(context)
        fallback_reason = str(exc) if isinstance(exc, attribution_llm.AttributionLLMConfigError) else f"{type(exc).__name__}: {exc}"
        result["message"] = (
            "LLM 事后归因尚未接入。当前 Attribution Context 已包含 ErrorCase、BacktestSummary、"
            "Diagnostics、Market Events 和 external_evidence，后续 LLM 将基于这些证据提出可验证归因假设。"
            f"真实 LLM Attribution 当前不可用：{type(exc).__name__}: {exc}。"
        )
        result["llm_fallback_reason"] = fallback_reason
        return result


def run_attribution_stub(context: dict[str, Any]) -> dict[str, Any]:
    return generate_hypotheses(context)
