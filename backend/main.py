from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

from fastapi import Body, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware

try:
    from dotenv import load_dotenv
except Exception:  # noqa: BLE001
    load_dotenv = None  # type: ignore[assignment]

BACKEND_ROOT = Path(__file__).resolve().parent
if load_dotenv is not None:
    load_dotenv(BACKEND_ROOT / ".env", override=False)

from api.evidence import router as evidence_router
from schemas.risk_schema import (
    AgentLogsResponse,
    BacktestSummary,
    HarnessRunRequest,
    HarnessRunResponse,
    HealthResponse,
    ReportGenerateRequest,
    RiskDiagnoseRequest,
    RiskDiagnoseResponse,
    RiskQueryRequest,
    RiskQueryResponse,
)
from services import (
    attribution_context_builder,
    attribution_hypothesis,
    attribution_stub,
    backtest_summary_builder,
    error_monitor,
    fengxiaoxian_answer_builder,
    fengxiaoxian_intent_router,
    fengxiaoxian_llm,
    fengxiaoxian_tool_router,
    harness_adapter,
    market_event_store,
    news_crawler_stub,
    profit_backtest_replay,
    report_service,
    risk_engine_adapter,
    runtime_store,
)


app = FastAPI(title="Risk Agent Backend", version="0.1.0")
app.include_router(evidence_router)

DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
    "http://localhost:3002",
    "http://127.0.0.1:3002",
]
EXTRA_CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("BACKEND_CORS_ORIGINS", "").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=DEFAULT_CORS_ORIGINS + EXTRA_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

TASK_LOGS: dict[str, dict] = {}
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
DYNAMIC_STRATEGY_NAME = "自动探索动态择优策略"
DYNAMIC_RULE_DISPLAY_NAME = "分时点自动探索最优规则组合"


def _rule_filter_value(rule_version: str | None) -> str | None:
    value = str(rule_version or "").strip()
    if value in DYNAMIC_RULE_VALUES:
        return None
    return value


def _is_dynamic_strategy_request(rule_version: str | None) -> bool:
    return str(rule_version or "").strip() in DYNAMIC_RULE_VALUES


def _is_dynamic_prediction_record(record: dict) -> bool:
    rule_version = str(record.get("rule_version") or "")
    active_rule = str(record.get("active_rule") or "")
    active_rule_source = str(record.get("active_rule_source") or "")
    return (
        active_rule in DYNAMIC_RULE_VALUES
        or active_rule_source == "harness"
        or rule_version.startswith("AUTO_")
    )


def _filter_records_by_rule(records: list[dict], rule_version: str | None) -> list[dict]:
    if _is_dynamic_strategy_request(rule_version):
        dynamic_records = [record for record in records if _is_dynamic_prediction_record(record)]
        return dynamic_records if dynamic_records else records
    rule = _rule_filter_value(rule_version)
    if not rule:
        return records
    return [
        record
        for record in records
        if str(record.get("rule_version") or "") == rule
        or str(record.get("active_rule") or "") == rule
    ]


def _profit_backtest_response(
    *,
    records: list[dict],
    error_cases: list[dict],
    actual_outcomes: list[dict],
    province: str | None,
    rule_version: str | None,
    limit_days: int | None = None,
    requested_start_date: str | None = None,
    requested_end_date: str | None = None,
    message_override: str | None = None,
) -> dict:
    summary = backtest_summary_builder.build_backtest_summary(records, error_cases)
    record_count = len(records)
    error_case_count = len(error_cases) if record_count else 0
    actual_outcome_count = len(actual_outcomes) if record_count else 0
    missing_actual_count = (
        sum(1 for case in error_cases if case.get("actual_direction") == "missing") if record_count else 0
    )
    evaluated_count = int(summary.get("evaluated_count") or 0)
    trade_count = int(summary.get("trade_count") or 0)

    if record_count == 0:
        status = "no_prediction_records"
        message = "当前窗口内暂无历史预测记录，请先在风险查询页运行风险查询，或使用自动补跑模式生成预测记录。"
    elif evaluated_count == 0:
        status = "actual_missing"
        message = "已找到历史预测记录，但尚未完成真实价格结果校验。请点击“运行收益回测”生成收益摘要。"
    elif missing_actual_count == evaluated_count:
        status = "actual_missing"
        message = "已找到预测记录，但真实日前/实时价格缺失，收益回测暂不可用。"
    elif missing_actual_count > 0:
        status = "partial"
        message = "已找到预测记录，但部分真实价格缺失，收益回测结果仅部分可用。"
    elif trade_count == 0:
        status = "partial"
        message = "已完成真实结果回收，但当前窗口没有可计入方向收益的有效交易记录。"
    else:
        status = "available"
        message = "收益回测已完成，摘要基于历史预测记录与真实价格结果校验计算。"

    if message_override:
        message = message_override
    dynamic_strategy = _is_dynamic_strategy_request(rule_version) or summary.get("rule_version") == "mixed"
    strategy_name = DYNAMIC_STRATEGY_NAME if dynamic_strategy else "统一规则策略"
    strategy_mode = "auto_dynamic_selection" if dynamic_strategy else "global_rule"
    rule_display_name = DYNAMIC_RULE_DISPLAY_NAME if dynamic_strategy else (summary.get("rule_version") or rule_version or "")
    visible_rule_version = "auto_dynamic_selection" if dynamic_strategy else (summary.get("rule_version") or rule_version or "")
    verified_start_date = summary.get("verified_start_date") or ""
    verified_end_date = summary.get("verified_end_date") or ""
    if record_count and (verified_start_date or verified_end_date):
        coverage_message = (
            f"当前已验证预测记录覆盖窗口：{verified_start_date or '-'} 至 {verified_end_date or '-'}。"
            "所选日期范围内未保存或未完成真实价格校验的预测记录不会进入本次收益回测。"
        )
    elif record_count:
        coverage_message = "当前存在预测记录，但尚未形成已验证记录窗口。请运行收益回测以读取真实日前/实时价格。"
    else:
        coverage_message = "当前所选窗口内没有可用于收益回测的历史预测记录。"
    display_summary = {
        **summary,
        "rule_version": visible_rule_version,
        "strategy_name": strategy_name,
        "strategy_mode": strategy_mode,
        "backtest_mode": "prediction_records",
        "rule_display_name": rule_display_name,
        "uses_per_timepoint_rules": bool(dynamic_strategy),
        "requested_start_date": requested_start_date or "",
        "requested_end_date": requested_end_date or "",
        "coverage_message": coverage_message,
    }

    return {
        **display_summary,
        "province": summary.get("province") or province or "",
        "rule_version": visible_rule_version,
        "strategy_name": strategy_name,
        "strategy_mode": strategy_mode,
        "backtest_mode": "prediction_records",
        "rule_display_name": rule_display_name,
        "uses_per_timepoint_rules": bool(dynamic_strategy),
        "requested_start_date": requested_start_date or "",
        "requested_end_date": requested_end_date or "",
        "verified_start_date": verified_start_date,
        "verified_end_date": verified_end_date,
        "coverage_message": coverage_message,
        "status": status,
        "message": message,
        "summary": display_summary,
        "record_count": record_count,
        "actual_outcome_count": actual_outcome_count,
        "error_case_count": error_case_count,
        "missing_actual_count": missing_actual_count,
        "limit_days": limit_days,
        "source": "runtime_store",
    }


@app.get("/")
def root() -> dict:
    return {
        "service": "risk-agent-backend",
        "message": "Backend API is running. Open the web console at http://localhost:3001/ when Next.js selects port 3001.",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", response_model=HealthResponse)
def health() -> dict:
    connected = risk_engine_adapter.check_risk_engine_available()
    return {
        "status": "ok",
        "service": "risk-agent-backend",
        "risk_engine_status": "connected" if connected else "fallback",
        "source": "real" if connected else "backend_fallback",
        "logs": risk_engine_adapter.get_last_logs(),
    }


@app.get("/debug/risk-engine")
def debug_risk_engine() -> dict:
    return risk_engine_adapter.debug_risk_engine()


@app.post("/debug/risk-query")
def debug_risk_query(payload: RiskQueryRequest) -> dict:
    return risk_engine_adapter.debug_risk_query(payload.model_dump())


@app.post("/api/risk/query", response_model=RiskQueryResponse)
def query_risk(payload: RiskQueryRequest) -> dict:
    return risk_engine_adapter.query_risk_real(payload.model_dump())


@app.get("/api/risk/result/{task_id}", response_model=RiskQueryResponse)
def risk_task_result(task_id: str) -> dict:
    result = risk_engine_adapter.get_risk_task_result(task_id)
    if not result:
        raise HTTPException(status_code=404, detail="risk task not found")
    runtime_store.save_prediction_result(result)
    return result


@app.post("/api/risk/diagnose", response_model=RiskDiagnoseResponse)
def diagnose_risk(payload: RiskDiagnoseRequest) -> dict:
    return risk_engine_adapter.diagnose_risk_real(payload.model_dump())


@app.post("/api/harness/run", response_model=HarnessRunResponse)
def run_harness(payload: HarnessRunRequest) -> dict:
    result = harness_adapter.run_harness_real(payload.model_dump())
    TASK_LOGS[result["task_id"]] = {
        "source": result["source"],
        "logs": result.get("logs", []),
    }
    return result


@app.get("/api/harness/result/{task_id}", response_model=HarnessRunResponse)
def harness_task_result(task_id: str) -> dict:
    result = harness_adapter.get_harness_task_result(task_id)
    if not result:
        raise HTTPException(status_code=404, detail="harness task not found")
    TASK_LOGS[task_id] = {
        "source": result["source"],
        "logs": result.get("logs", []),
    }
    return result


@app.get("/api/predictions/recent")
def recent_predictions(province: str | None = None, limit: int = Query(default=50, ge=1, le=500)) -> dict:
    return {
        "records": runtime_store.list_prediction_records(province=province, limit=limit),
    }


@app.post("/api/monitor/evaluate")
def monitor_evaluate(payload: dict = Body(...)) -> dict:
    return error_monitor.evaluate_monitor_window(payload)


@app.get("/api/error-cases/recent")
def recent_error_cases(province: str | None = None, limit: int = Query(default=50, ge=1, le=500)) -> dict:
    return {
        "records": runtime_store.list_error_cases(province=province, limit=limit),
    }


@app.get("/api/backtest/recent-summary")
def recent_backtest_summary(
    province: str | None = None,
    rule_version: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit_days: int = Query(default=30, ge=1, le=365),
) -> dict:
    records = runtime_store.filter_prediction_records(
        province=province,
        start_date=start_date,
        end_date=end_date,
    )
    records = _filter_records_by_rule(records, rule_version)
    dates = sorted({str(record.get("target_date") or "") for record in records if record.get("target_date")})
    if dates and not start_date and not end_date:
        allowed_dates = set(dates[-limit_days:])
        records = [record for record in records if str(record.get("target_date") or "") in allowed_dates]
        start_date = min(allowed_dates)
        end_date = max(allowed_dates)
    error_cases = runtime_store.filter_error_cases(
        province=province,
        start_date=start_date,
        end_date=end_date,
        rule_version=_rule_filter_value(rule_version),
    )
    actual_outcomes = runtime_store.filter_actual_outcomes(
        province=province,
        start_date=start_date,
        end_date=end_date,
    )
    if dates and not start_date and not end_date:
        error_cases = [case for case in error_cases if str(case.get("target_date") or "") in allowed_dates]
        actual_outcomes = [outcome for outcome in actual_outcomes if str(outcome.get("target_date") or "") in allowed_dates]
    return _profit_backtest_response(
        records=records,
        error_cases=error_cases,
        actual_outcomes=actual_outcomes,
        province=province,
        rule_version=rule_version,
        limit_days=limit_days,
        requested_start_date=start_date,
        requested_end_date=end_date,
    )


@app.post("/api/backtest/run-profit-evaluation")
def run_profit_evaluation(payload: dict = Body(...)) -> dict:
    province = payload.get("province")
    start_date = str(payload.get("start_date") or "")
    end_date = str(payload.get("end_date") or "")
    rule_version = str(payload.get("rule_version") or "")
    timepoint = payload.get("timepoint")
    backtest_mode = str(payload.get("backtest_mode") or "current_best_replay")
    if backtest_mode not in {"prediction_records", "existing_prediction_records"}:
        try:
            return profit_backtest_replay.run_profit_backtest(
                {
                    "province": province,
                    "start_date": start_date,
                    "end_date": end_date,
                    "rule_version": rule_version or "auto",
                    "timepoint": timepoint or "all",
                    "backtest_mode": "current_best_replay",
                }
            )
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "failed",
                "message": f"收益回测执行失败：{type(exc).__name__}: {exc}",
                "province": province or "",
                "rule_version": rule_version or "auto",
                "backtest_target": "auto_dynamic_selection" if _is_dynamic_strategy_request(rule_version) else "single_rule",
                "strategy_name": DYNAMIC_STRATEGY_NAME if _is_dynamic_strategy_request(rule_version) else f"指定规则回测：{rule_version}",
                "strategy_mode": "auto_dynamic_selection" if _is_dynamic_strategy_request(rule_version) else "single_rule",
                "backtest_mode": "current_best_replay",
                "rule_display_name": DYNAMIC_RULE_DISPLAY_NAME if _is_dynamic_strategy_request(rule_version) else f"指定规则回测：{rule_version}",
                "uses_per_timepoint_rules": _is_dynamic_strategy_request(rule_version),
                "requested_start_date": start_date,
                "requested_end_date": end_date,
                "actual_window": {"start_date": "", "end_date": ""},
                "window": f"{start_date} 至 {end_date}",
                "record_count": 0,
                "evaluated_count": 0,
                "trade_count": 0,
                "correct_count": 0,
                "wrong_count": 0,
                "win_rate": None,
                "direction_accuracy": None,
                "total_pnl": None,
                "avg_pnl_per_trade": None,
                "max_gain": None,
                "max_loss": None,
                "profit_factor": None,
                "insufficient_sample_rate": None,
                "actual_missing_rate": None,
                "zero_spread_rate": None,
                "strong_signal_accuracy": None,
                "source": "current_best_replay",
                "summary": {},
                "trade_records": [],
                "pnl_by_timepoint": [],
                "pnl_by_rule": [],
            }

    records = runtime_store.filter_prediction_records(
        province=province,
        start_date=start_date or None,
        end_date=end_date or None,
        timepoint=timepoint,
    )
    records = _filter_records_by_rule(records, rule_version)
    if not records:
        return _profit_backtest_response(
            records=[],
            error_cases=[],
            actual_outcomes=[],
            province=province,
            rule_version=rule_version,
            requested_start_date=start_date,
            requested_end_date=end_date,
            message_override="当前窗口内暂无预测记录，暂无法计算收益回测。请先在风险查询页运行风险查询并生成 PredictionRecord。",
        )

    monitor_result = error_monitor.evaluate_monitor_window(
        {
            "province": province,
            "start_date": start_date,
            "end_date": end_date,
            "timepoint": timepoint,
            "rule_version": rule_version,
        }
    )
    evaluated_error_cases = monitor_result.get("error_cases") or []
    actual_outcomes = monitor_result.get("actual_outcomes") or []
    return _profit_backtest_response(
        records=records,
        error_cases=evaluated_error_cases,
        actual_outcomes=actual_outcomes,
        province=province,
        rule_version=rule_version,
        requested_start_date=start_date,
        requested_end_date=end_date,
    )


@app.post("/api/market-events")
def create_market_event(payload: dict = Body(...)) -> dict:
    return market_event_store.save_market_event(payload)


@app.get("/api/market-events")
def list_market_events(
    province: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    event_type: str | None = None,
    importance: str | None = None,
    factor: str | None = None,
) -> dict:
    return {
        "events": market_event_store.list_market_events(
            {
                "province": province,
                "start_date": start_date,
                "end_date": end_date,
                "event_type": event_type,
                "importance": importance,
                "factor": factor,
            }
        )
    }


@app.get("/api/market-events/context")
def market_events_context(
    province: str,
    start_date: str,
    end_date: str,
    factors: str | None = None,
) -> dict:
    factor_list = [item.strip() for item in (factors or "").split(",") if item.strip()]
    return {
        "province": province,
        "start_date": start_date,
        "end_date": end_date,
        "events": market_event_store.get_market_events_for_context(
            province,
            start_date,
            end_date,
            factor_list or None,
        ),
    }


@app.patch("/api/market-events/{event_id}")
def patch_market_event(event_id: str, payload: dict = Body(...)) -> dict:
    result = market_event_store.update_market_event(event_id, payload)
    if not result.get("updated"):
        raise HTTPException(status_code=404, detail="market event not found")
    return result


@app.delete("/api/market-events/{event_id}")
def remove_market_event(event_id: str) -> dict:
    result = market_event_store.delete_market_event(event_id)
    if not result.get("deleted"):
        raise HTTPException(status_code=404, detail="market event not found")
    return result


@app.get("/api/news-crawler/status")
def news_crawler_status() -> dict:
    return news_crawler_stub.crawler_status()


@app.post("/api/attribution/context")
def attribution_context(payload: dict | None = Body(default=None)) -> dict:
    payload = payload or {}
    error_case_ids = payload.get("error_case_ids") or []
    if error_case_ids:
        cases = runtime_store.get_error_cases_by_ids(error_case_ids)
    else:
        cases = runtime_store.list_error_cases(province=payload.get("province"), limit=int(payload.get("limit") or 50))
    context = attribution_context_builder.build_attribution_context(cases)
    runtime_store.save_attribution_context(context)
    return context


@app.post("/api/attribution/run")
def attribution_run(payload: dict | None = Body(default=None)) -> dict:
    payload = payload or {}
    context = payload.get("context") if isinstance(payload.get("context"), dict) else None
    if context is None:
        error_case_ids = payload.get("error_case_ids") or []
        if error_case_ids:
            cases = runtime_store.get_error_cases_by_ids(error_case_ids)
            context = attribution_context_builder.build_attribution_context(cases)
            runtime_store.save_attribution_context(context)
        else:
            context_id = str(payload.get("context_id") or "")
            context = runtime_store.find_by_id("attribution_contexts.jsonl", "context_id", context_id)
            if context is None:
                cases = runtime_store.list_error_cases(
                    province=payload.get("province"),
                    limit=int(payload.get("limit") or 50),
                )
                context = attribution_context_builder.build_attribution_context(cases)
                runtime_store.save_attribution_context(context)
    result = attribution_stub.generate_hypotheses(context)
    runtime_store.save_attribution_run(result)
    for hypothesis in result.get("hypotheses") or []:
        hypothesis["status"] = "proposed"
        runtime_store.save_attribution_hypothesis(hypothesis)
        for suggestion in hypothesis.get("suggested_experiments") or []:
            suggestion["status"] = "proposed"
            runtime_store.save_experiment_suggestion(suggestion)
    return result


@app.get("/api/attribution/hypotheses/recent")
def recent_attribution_hypotheses(
    status: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict:
    return {
        "records": runtime_store.list_attribution_hypotheses(status=status, limit=limit),
        "status_machine": ["proposed", "testing", "validated", "rejected"],
        "message": "AttributionHypothesis 仅是假设，不直接修改规则；必须经 Harness + Backtest + Selector 验证。",
    }


@app.post("/api/attribution/validate")
def validate_attribution_hypothesis(payload: dict = Body(...)) -> dict:
    result = attribution_hypothesis.build_validation_result(
        hypothesis_id=str(payload.get("hypothesis_id") or ""),
        tested_rule=str(payload.get("tested_rule") or ""),
        baseline_rule=str(payload.get("baseline_rule") or ""),
        baseline_metrics=payload.get("baseline_metrics") if isinstance(payload.get("baseline_metrics"), dict) else {},
        tested_metrics=payload.get("tested_metrics") if isinstance(payload.get("tested_metrics"), dict) else {},
    )
    runtime_store.save_validation_result(result)
    return result


@app.post("/api/fengxiaoxian/chat")
def fengxiaoxian_chat(payload: dict = Body(...)) -> dict:
    normalized = fengxiaoxian_intent_router.enrich_params_from_question(payload)
    question = str(normalized.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question is required")
    session_id = str(normalized.get("session_id") or f"fx-session-{runtime_store.now_iso()}")
    intent_result = fengxiaoxian_intent_router.detect_intent(question)
    intent = str(intent_result.get("intent") or "unknown")
    runtime_store.save_fengxiaoxian_message(
        {
            "session_id": session_id,
            "page_context": normalized.get("page_context"),
            "province": normalized.get("province"),
            "date": normalized.get("date"),
            "timepoint": normalized.get("timepoint"),
            "role": "user",
            "content": question,
        }
    )
    try:
        tool_result = fengxiaoxian_tool_router.run_tool(intent, question, normalized)
    except Exception as exc:  # noqa: BLE001
        tool_result = {
            "status": "error",
            "summary": "当前助手未能完成查询，请稍后重试或进一步限定省份、日期和时点。",
            "warning": f"{type(exc).__name__}: {exc}",
        }
    raw_tool_status = str(tool_result.get("status") or "")
    if raw_tool_status in {"available", "success"}:
        tool_status = "success"
    elif raw_tool_status == "partial":
        tool_status = "partial"
    elif raw_tool_status == "insufficient_data":
        tool_status = "insufficient_data"
    else:
        tool_status = "failed"
    template_response = fengxiaoxian_answer_builder.build_answer(intent, normalized, tool_result)
    llm_status = fengxiaoxian_llm.llm_config_status()
    print(f"[FengXiaoxian] question={question}")
    print(f"[FengXiaoxian] intent={intent}")
    print(f"[FengXiaoxian] tool_used={intent if tool_status != 'failed' else 'none'}")
    print(f"[FengXiaoxian] tool_status={tool_status}")
    print(f"[FengXiaoxian] llm_configured={bool(llm_status.get('llm_configured'))}")
    llm_response = fengxiaoxian_llm.generate_business_answer(
        question,
        intent,
        tool_result,
        {
            "province": normalized.get("province"),
            "date": normalized.get("date"),
            "timepoint": normalized.get("timepoint"),
            "page_context": normalized.get("page_context"),
        },
    )
    print(f"[FengXiaoxian] llm_called={bool(llm_response.get('llm_called'))}")
    print(f"[FengXiaoxian] llm_skip_reason={llm_response.get('llm_skip_reason')}")
    print(f"[FengXiaoxian] token_usage={llm_response.get('token_usage') or {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0}}")
    response = {
        **template_response,
        "answer": llm_response.get("answer") or template_response.get("answer"),
        "confidence": llm_response.get("confidence") or template_response.get("confidence"),
        "evidence": llm_response.get("evidence") or template_response.get("evidence") or [],
        "warning": llm_response.get("warning") or template_response.get("warning"),
        "source": llm_response.get("source") or "template",
        "llm_fallback_reason": llm_response.get("llm_fallback_reason"),
        "llm_called": bool(llm_response.get("llm_called")),
        "llm_skip_reason": llm_response.get("llm_skip_reason"),
        "token_usage": llm_response.get("token_usage") or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "session_id": session_id,
        "intent": intent,
        "llm_enabled": bool(llm_status.get("llm_configured")),
        "tool_used": intent if tool_status != "failed" else "none",
        "tool_status": tool_status,
        "tool_result_status": raw_tool_status,
        "matched_keywords": intent_result.get("matched_keywords") or [],
    }
    runtime_store.save_fengxiaoxian_message(
        {
            "session_id": session_id,
            "page_context": normalized.get("page_context"),
            "province": normalized.get("province"),
            "date": normalized.get("date"),
            "timepoint": normalized.get("timepoint"),
            "role": "assistant",
            "content": response.get("answer"),
            "answer_type": response.get("answer_type"),
            "evidence": response.get("evidence") or [],
        }
    )
    return response


@app.get("/api/fengxiaoxian/health")
def fengxiaoxian_health() -> dict:
    return fengxiaoxian_llm.llm_config_status()


@app.post("/api/fengxiaoxian/llm-test")
def fengxiaoxian_llm_test(payload: dict = Body(...)) -> dict:
    message = str(payload.get("message") or "请用一句话说明你是谁")
    return fengxiaoxian_llm.test_llm(message)


@app.post("/api/report/generate")
def generate_report(payload: ReportGenerateRequest) -> Response:
    try:
        pdf_bytes, filename = report_service.generate_pdf_report(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/backtest/summary", response_model=BacktestSummary)
def backtest_summary(province: str = "宁夏") -> dict:
    return risk_engine_adapter.backtest_summary({"province": province})


@app.get("/api/agent/logs", response_model=AgentLogsResponse)
def agent_logs(task_id: str) -> dict:
    if task_id in TASK_LOGS:
        return TASK_LOGS[task_id]
    logs = risk_engine_adapter.get_last_logs() + harness_adapter.get_last_logs()
    return {
        "source": "backend_fallback",
        "logs": logs,
    }
