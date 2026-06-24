from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = PROJECT_ROOT / "prompts" / "attribution_prompt.md"
DEFAULT_TIMEOUT_SECONDS = 45


class AttributionLLMConfigError(RuntimeError):
    pass


class AttributionLLMResponseError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _config() -> dict[str, str]:
    base_url = (os.getenv("ATTRIBUTION_LLM_BASE_URL") or "").rstrip("/")
    api_key = os.getenv("ATTRIBUTION_LLM_API_KEY") or ""
    model = os.getenv("ATTRIBUTION_LLM_MODEL") or ""
    if not base_url or not api_key or not model:
        missing = [
            name
            for name, value in {
                "ATTRIBUTION_LLM_BASE_URL": base_url,
                "ATTRIBUTION_LLM_API_KEY": api_key,
                "ATTRIBUTION_LLM_MODEL": model,
            }.items()
            if not value
        ]
        raise AttributionLLMConfigError(f"LLM 环境变量未配置：{', '.join(missing)}")
    return {
        "base_url": base_url,
        "api_key": api_key,
        "model": model,
    }


def _prompt_template() -> str:
    if not PROMPT_PATH.exists():
        raise AttributionLLMConfigError(f"Prompt 模板不存在：{PROMPT_PATH}")
    return PROMPT_PATH.read_text(encoding="utf-8")


def _compact_context(context: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "context_id",
        "created_at",
        "case_count",
        "prediction_records",
        "actual_outcomes",
        "error_cases",
        "diagnostics_summary",
        "backtest_summary",
        "harness_summary",
        "market_events",
        "external_evidence",
        "market_context",
        "summary_stats",
    }
    compact = {key: context.get(key) for key in allowed if key in context}
    cases = compact.get("error_cases")
    if isinstance(cases, list):
        compact["error_cases"] = cases[:30]
    predictions = compact.get("prediction_records")
    if isinstance(predictions, list):
        compact["prediction_records"] = predictions[:30]
    actual_outcomes = compact.get("actual_outcomes")
    if isinstance(actual_outcomes, list):
        compact["actual_outcomes"] = actual_outcomes[:30]
    market_events = compact.get("market_events")
    if isinstance(market_events, list):
        compact["market_events"] = market_events[:30]
    external_evidence = compact.get("external_evidence")
    if isinstance(external_evidence, dict):
        compact["external_evidence"] = {
            "rules": (external_evidence.get("rules") or [])[:20]
            if isinstance(external_evidence.get("rules"), list)
            else [],
            "news": (external_evidence.get("news") or [])[:20]
            if isinstance(external_evidence.get("news"), list)
            else [],
            "data_validation": (external_evidence.get("data_validation") or [])[:10]
            if isinstance(external_evidence.get("data_validation"), list)
            else [],
        }
    return compact


def _extract_json(text: str) -> dict[str, Any]:
    raw = text.strip()
    try:
        value = json.loads(raw)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", raw, flags=re.S)
    if not match:
        raise AttributionLLMResponseError("LLM 返回内容不是 JSON")
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise AttributionLLMResponseError(f"LLM JSON 解析失败：{exc}") from exc
    if not isinstance(value, dict):
        raise AttributionLLMResponseError("LLM JSON 顶层必须是 object")
    return value


def _chat_completion(config: dict[str, str], context: dict[str, Any]) -> dict[str, Any]:
    url = config["base_url"]
    if not url.endswith("/chat/completions"):
        url = f"{url}/chat/completions"
    payload = {
        "model": config["model"],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": _prompt_template(),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "task": "generate_attribution_hypotheses_only",
                        "context": _compact_context(context),
                    },
                    ensure_ascii=False,
                    default=str,
                ),
            },
        ],
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {config['api_key']}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    timeout = int(os.getenv("ATTRIBUTION_LLM_TIMEOUT_SECONDS") or DEFAULT_TIMEOUT_SECONDS)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise AttributionLLMResponseError(f"LLM HTTP {exc.code}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise AttributionLLMResponseError(f"LLM 请求失败：{type(exc).__name__}: {exc}") from exc
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise AttributionLLMResponseError(f"LLM HTTP 响应不是 JSON：{exc}") from exc
    content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    if not content:
        raise AttributionLLMResponseError("LLM 返回 message.content 为空")
    return _extract_json(content)


def _related_case_ids(context: dict[str, Any]) -> list[str]:
    cases = context.get("error_cases") or context.get("cases") or []
    return [str(case.get("record_id") or case.get("error_id") or "") for case in cases if isinstance(case, dict)][:20]


def _safe_confidence(value: Any) -> float:
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        confidence = 0.5
    return max(0.0, min(1.0, confidence))


def _normalize_experiment(hypothesis_id: str, experiment: dict[str, Any]) -> dict[str, Any]:
    priority = str(experiment.get("priority") or "medium").lower()
    if priority not in {"high", "medium", "low"}:
        priority = "medium"
    rule_patch = experiment.get("rule_patch") if isinstance(experiment.get("rule_patch"), dict) else {}
    return {
        "suggestion_id": f"sug-{uuid.uuid4().hex[:16]}",
        "hypothesis_id": hypothesis_id,
        "source": "llm_attribution",
        "experiment_name": str(experiment.get("experiment_name") or experiment.get("name") or "LLM 归因实验建议"),
        "reason": str(experiment.get("reason") or "LLM 提出的待验证实验建议。"),
        "rule_patch": rule_patch,
        "priority": priority,
        "status": "proposed",
        "created_at": _now(),
        "tested_at": None,
        "result_summary": None,
    }


def _normalize_evidence_item(item: dict[str, Any]) -> dict[str, Any]:
    evidence_type = str(item.get("evidence_type") or "data_validation")
    if evidence_type not in {"rule", "news", "data_validation", "backtest", "diagnostics"}:
        evidence_type = "data_validation"
    support_level = str(item.get("support_level") or "weak")
    if support_level not in {"strong", "medium", "weak", "conflicting"}:
        support_level = "weak"
    verified_status = str(item.get("verified_status") or "unverified")
    if verified_status not in {"unverified", "verified", "deprecated"}:
        verified_status = "unverified"
    return {
        "evidence_id": str(item.get("evidence_id") or ""),
        "evidence_type": evidence_type,
        "source_record_id": str(item.get("source_record_id") or ""),
        "source_title": str(item.get("source_title") or item.get("title") or ""),
        "source_url": str(item.get("source_url")) if item.get("source_url") not in {None, ""} else None,
        "summary": str(item.get("summary") or item.get("content_summary") or ""),
        "related_factors": [
            str(value)
            for value in (item.get("related_factors") if isinstance(item.get("related_factors"), list) else [])
        ],
        "support_level": support_level,
        "verified_status": verified_status,
        "source_type": str(item.get("source_type") or ""),
    }


def _default_experiment(raw: dict[str, Any]) -> dict[str, Any]:
    driver = str(raw.get("main_driver") or raw.get("driver") or "").lower()
    description = str(raw.get("description") or raw.get("summary") or "LLM 归因假设")
    if "momentum" in driver or "动量" in description:
        return {
            "reason": "测试价差动量特征是否改善收益表现。",
            "rule_patch": {
                "add_features": ["spread_momentum"],
                "candidate_rule_id": "AUTO_spread_momentum",
                "validation_metrics": ["total_pnl", "win_rate", "profit_factor", "sample_coverage"],
            },
            "priority": "medium",
        }
    if "7" in driver or "延续" in description or "continuation" in driver:
        return {
            "reason": "测试近7日同小时正价差占比是否改善收益表现。",
            "rule_patch": {
                "add_features": ["last_7_days_same_hour_positive_ratio"],
                "candidate_rule_id": "AUTO_last_7_days_same_hour_positive_ratio",
                "validation_metrics": ["total_pnl", "win_rate", "profit_factor", "sample_coverage"],
            },
            "priority": "medium",
        }
    return {
        "reason": "LLM 未给出可执行实验，先沉淀更多 ErrorCase 并保持 proposed 状态。",
        "rule_patch": {
            "action": "collect_more_cases",
            "validation_metrics": ["case_count"],
        },
        "priority": "low",
    }


def _normalize_hypothesis(raw: dict[str, Any], context: dict[str, Any], index: int) -> dict[str, Any]:
    hypothesis_id = f"hyp-{uuid.uuid4().hex[:16]}"
    raw_experiments = raw.get("suggested_experiments") if isinstance(raw.get("suggested_experiments"), list) else []
    if not raw_experiments:
        raw_experiments = [_default_experiment(raw)]
    evidence = [
        _normalize_evidence_item(item)
        for item in (raw.get("evidence") if isinstance(raw.get("evidence"), list) else [])
        if isinstance(item, dict)
    ]
    return {
        "hypothesis_id": hypothesis_id,
        "status": "proposed",
        "source": "llm",
        "summary": str(raw.get("summary") or raw.get("description") or f"LLM 归因假设 H{index}"),
        "description": str(raw.get("description") or raw.get("summary") or f"LLM 归因假设 H{index}"),
        "main_driver": str(raw.get("main_driver") or raw.get("driver") or "unknown"),
        "reasoning": str(raw.get("reasoning") or ""),
        "supporting_evidence": [
            str(item)
            for item in (raw.get("supporting_evidence") if isinstance(raw.get("supporting_evidence"), list) else [])
        ],
        "evidence": evidence,
        "evidence_insufficient": bool(raw.get("evidence_insufficient")),
        "confidence": _safe_confidence(raw.get("confidence")),
        "affected_provinces": [
            str(item)
            for item in (raw.get("affected_provinces") if isinstance(raw.get("affected_provinces"), list) else [])
        ],
        "affected_timepoints": [
            str(item)
            for item in (raw.get("affected_timepoints") if isinstance(raw.get("affected_timepoints"), list) else [])
        ],
        "related_factors": [
            str(item)
            for item in (raw.get("related_factors") if isinstance(raw.get("related_factors"), list) else [])
        ],
        "created_at": _now(),
        "generated_at": _now(),
        "related_error_cases": _related_case_ids(context),
        "suggested_experiments": [
            _normalize_experiment(hypothesis_id, experiment)
            for experiment in raw_experiments
            if isinstance(experiment, dict)
        ],
    }


def validate_hypothesis_output(raw: dict[str, Any]) -> dict[str, Any]:
    hypotheses = raw.get("hypotheses")
    if not isinstance(hypotheses, list):
        raise AttributionLLMResponseError("LLM 输出缺少 hypotheses")
    for index, hypothesis in enumerate(hypotheses, start=1):
        if not isinstance(hypothesis, dict):
            raise AttributionLLMResponseError(f"hypotheses[{index}] 不是 object")
        for key in ["description", "reasoning", "evidence", "confidence", "suggested_experiments"]:
            if key not in hypothesis:
                raise AttributionLLMResponseError(f"hypotheses[{index}] 缺少 {key}")
        if not isinstance(hypothesis.get("supporting_evidence"), list):
            hypothesis["supporting_evidence"] = []
        evidence = hypothesis.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            raise AttributionLLMResponseError(f"hypotheses[{index}].evidence 必须是非空 list")
        evidence_types: set[str] = set()
        has_data_validation = False
        for evidence_index, item in enumerate(evidence, start=1):
            if not isinstance(item, dict):
                raise AttributionLLMResponseError(f"hypotheses[{index}].evidence[{evidence_index}] 不是 object")
            for key in ["evidence_type", "source_title", "summary", "support_level"]:
                if key not in item:
                    raise AttributionLLMResponseError(f"hypotheses[{index}].evidence[{evidence_index}] 缺少 {key}")
            evidence_type = str(item.get("evidence_type") or "")
            evidence_types.add(evidence_type)
            has_data_validation = has_data_validation or evidence_type == "data_validation"
        if evidence_types == {"news"}:
            for item in evidence:
                if str(item.get("support_level") or "") == "strong":
                    item["support_level"] = "weak"
            hypothesis["evidence_insufficient"] = True
            limitations = raw.setdefault("limitations", [])
            if isinstance(limitations, list):
                limitations.append("存在只依赖新闻的假设，已按弱证据处理，不能直接进入采纳。")
        if not has_data_validation:
            hypothesis["evidence_insufficient"] = True
            limitations = raw.setdefault("limitations", [])
            if isinstance(limitations, list):
                limitations.append("部分假设缺少数据验证证据，必须补充 Backtest/Diagnostics 后才能进入采纳判断。")
        confidence = _safe_confidence(hypothesis.get("confidence"))
        hypothesis["confidence"] = confidence
        experiments = hypothesis.get("suggested_experiments")
        if not isinstance(experiments, list) or not experiments:
            raise AttributionLLMResponseError(f"hypotheses[{index}].suggested_experiments 不能为空")
        for exp_index, experiment in enumerate(experiments, start=1):
            if not isinstance(experiment, dict):
                raise AttributionLLMResponseError(f"hypotheses[{index}].suggested_experiments[{exp_index}] 不是 object")
            rule_patch = experiment.get("rule_patch")
            if not isinstance(rule_patch, dict) or not rule_patch:
                raise AttributionLLMResponseError(
                    f"hypotheses[{index}].suggested_experiments[{exp_index}] 缺少 rule_patch"
                )
    if "limitations" not in raw:
        raw["limitations"] = []
    if not isinstance(raw.get("limitations"), list):
        raw["limitations"] = [str(raw.get("limitations"))]
    return raw


def _normalize_result(raw: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    raw = validate_hypothesis_output(raw)
    raw_hypotheses = raw.get("hypotheses") if isinstance(raw.get("hypotheses"), list) else []
    hypotheses = [
        _normalize_hypothesis(hypothesis, context, index + 1)
        for index, hypothesis in enumerate(raw_hypotheses)
        if isinstance(hypothesis, dict)
    ]
    experiment_suggestions = [
        experiment
        for hypothesis in hypotheses
        for experiment in hypothesis.get("suggested_experiments", [])
    ]
    return {
        "run_id": f"hyp-run-{context.get('context_id') or uuid.uuid4().hex[:12]}",
        "source": "llm",
        "status": "completed",
        "llm_fallback_reason": None,
        "message": "真实 LLM Attribution 已生成假设；假设不会直接修改规则，必须经 Harness + Backtest + Selector 验证。",
        "context_id": context.get("context_id") or "",
        "created_at": _now(),
        "llm_model": os.getenv("ATTRIBUTION_LLM_MODEL") or "",
        "summary": str(raw.get("summary") or ""),
        "limitations": [
            str(item)
            for item in (raw.get("limitations") if isinstance(raw.get("limitations"), list) else [])
        ],
        "hypotheses": hypotheses,
        "experiment_suggestions": experiment_suggestions,
        "suggested_experiments": experiment_suggestions,
        "validation_required": True,
    }


def generate_hypotheses(context: dict[str, Any]) -> dict[str, Any]:
    config = _config()
    raw = _chat_completion(config, context)
    return _normalize_result(raw, context)
