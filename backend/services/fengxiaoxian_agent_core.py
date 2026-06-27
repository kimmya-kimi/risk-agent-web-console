from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Callable

from . import (
    fengxiaoxian_entity_parser,
    fengxiaoxian_llm,
    runtime_store,
)


MAX_AGENT_LOOPS = 3
MAX_TOOL_CALLS = 8


TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "query_risk_summary": {
        "description": "查询某省某日全日风险摘要、风险等级分布、重点时段和数据质量。",
        "args": ["province", "date", "rule_version"],
    },
    "query_risk_hours": {
        "description": "查询某省某日 24 点正负价差概率、风险分、可信度和原因标签。",
        "args": ["province", "date", "rule_version"],
    },
    "query_hour_detail": {
        "description": "查询某省某日某一小时的风险详情和样本诊断。",
        "args": ["province", "date", "hour", "rule_version"],
    },
    "query_backtest": {
        "description": "查询某省指定窗口内的方向收益回测表现。",
        "args": ["province", "start_date", "end_date", "rule_version"],
    },
    "generate_risk_report": {
        "description": "生成某省某日风险日报所需的结构化报告素材。",
        "args": ["province", "date", "rule_version"],
    },
}

TOOL_ALIASES = {
    "risk_query_24h": "query_risk_hours",
    "risk_query_all": "query_risk_hours",
    "risk_query": "query_hour_detail",
    "risk_summary": "query_risk_summary",
    "risk_detail": "query_hour_detail",
    "backtest_summary": "query_backtest",
    "profit_backtest": "query_backtest",
    "report_generator": "generate_risk_report",
}

SAFETY_PATTERN = re.compile(r"(api[_ -]?key|密钥|密码|password|passwd|token|连接串|connection string)", re.I)


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _normalize_date(value: Any) -> str:
    return fengxiaoxian_entity_parser.normalize_date(value)


def _normalize_timepoint(value: Any) -> str:
    return fengxiaoxian_entity_parser.normalize_timepoint(value)


def _normalize_hour(value: Any) -> str:
    text = _normalize_timepoint(value)
    if text == "all":
        return "all"
    return text


def _date_shift(value: str, days: int) -> str:
    try:
        parsed = datetime.strptime(_normalize_date(value), "%Y-%m-%d")
    except ValueError:
        parsed = datetime.now()
    return (parsed + timedelta(days=days)).strftime("%Y-%m-%d")


def _rule_value(value: Any) -> str:
    text = str(value or "").strip()
    if text in {"", "自动择优"}:
        return "auto"
    return text


def _safe_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _prediction_direction(item: dict[str, Any]) -> str:
    level = str(item.get("direction_level") or "")
    pos = _safe_float(item.get("prob_positive"))
    neg = _safe_float(item.get("prob_negative"))
    try:
        sample_count = int(item.get("sample_count") or 0)
    except (TypeError, ValueError):
        sample_count = 0
    if sample_count <= 0 or "样本不足" in level:
        return "insufficient"
    if pos is None or neg is None:
        return "insufficient"
    if abs(pos - neg) < 1e-9:
        return "neutral"
    return "positive" if pos > neg else "negative"


def _direction_label(item: dict[str, Any]) -> str:
    direction = _prediction_direction(item)
    if direction == "positive":
        return "正价差倾向"
    if direction == "negative":
        return "负价差风险"
    if direction == "insufficient":
        return "样本不足"
    return "中性观望"


def _item_summary(item: dict[str, Any]) -> dict[str, Any]:
    diagnostics = item.get("diagnostics") if isinstance(item.get("diagnostics"), dict) else {}
    return {
        "timepoint": item.get("timepoint") or item.get("slot") or "",
        "risk_score": item.get("risk_score"),
        "risk_level": item.get("risk_level"),
        "direction_level": item.get("direction_level") or "",
        "direction_label": _direction_label(item),
        "prob_positive": item.get("prob_positive"),
        "prob_negative": item.get("prob_negative"),
        "confidence": item.get("confidence") or "",
        "sample_count": item.get("sample_count") or 0,
        "action_suggestion": item.get("action_suggestion") or item.get("recommendation") or "",
        "rule_version": item.get("rule_version") or "",
        "reason_tags": item.get("reason_tags") or [],
        "fallback_reason": diagnostics.get("fallback_reason") or item.get("fallback_reason") or "",
    }


def _summarize_items(items: list[dict[str, Any]]) -> dict[str, Any]:
    summarized = [_item_summary(item) for item in items if isinstance(item, dict)]
    positive = [item for item in summarized if item["direction_label"] == "正价差倾向"]
    negative = [item for item in summarized if item["direction_label"] == "负价差风险"]
    neutral = [item for item in summarized if item["direction_label"] == "中性观望"]
    insufficient = [item for item in summarized if item["direction_label"] == "样本不足"]
    high_risk = [
        item
        for item in summarized
        if str(item.get("risk_level") or "") in {"高", "极高"} or (_safe_float(item.get("risk_score")) or 0) >= 70
    ]
    strong = [
        item
        for item in summarized
        if str(item.get("direction_level") or "") in {"强正向", "强负向"}
        or abs((_safe_float(item.get("prob_positive")) or 0) - (_safe_float(item.get("prob_negative")) or 0)) >= 0.3
    ]
    low_confidence = [item for item in summarized if str(item.get("confidence") or "") in {"低", "低可信", "样本不足"}]
    missing_tag_count = sum(1 for item in summarized if "数据部分缺失" in (item.get("reason_tags") or []))
    top_slots = sorted(
        summarized,
        key=lambda item: (_safe_float(item.get("risk_score")) or abs((_safe_float(item.get("prob_positive")) or 0) - (_safe_float(item.get("prob_negative")) or 0)) * 100),
        reverse=True,
    )[:8]
    return {
        "slot_count": len(summarized),
        "positive_count": len(positive),
        "negative_count": len(negative),
        "neutral_count": len(neutral),
        "insufficient_count": len(insufficient),
        "high_risk_slots_count": len(high_risk),
        "strong_signal_count": len(strong),
        "low_confidence_count": len(low_confidence),
        "data_missing_tag_count": missing_tag_count,
        "recommended_slots": [
            item.get("timepoint")
            for item in top_slots
            if item.get("direction_label") in {"正价差倾向", "负价差风险"} and item.get("timepoint")
        ][:6],
        "top_slots": top_slots,
    }


def _business_status(raw_status: str) -> str:
    if raw_status in {"success", "available", "done", "finished"}:
        return "success"
    if raw_status in {"partial", "cached"}:
        return "partial"
    if raw_status in {"insufficient_data", "real_empty", "real_unparsed"}:
        return "insufficient_data"
    if raw_status in {"failed", "error"}:
        return "failed"
    return "success" if not raw_status else raw_status


def query_risk_hours(province: str, date: str, rule_version: str = "auto") -> dict[str, Any]:
    from . import risk_engine_adapter

    params = {
        "province": province,
        "target_date": _normalize_date(date),
        "timepoint": "all",
        "rule_version": _rule_value(rule_version),
        "rule_mode": "global_rule",
    }
    response = risk_engine_adapter.query_risk_real(params)
    items = response.get("items") if isinstance(response.get("items"), list) else []
    summarized_items = [_item_summary(item) for item in items if isinstance(item, dict)]
    summary = _summarize_items(items)
    status = "success" if summarized_items else "insufficient_data"
    return {
        "status": status,
        "tool": "query_risk_hours",
        "province": response.get("province") or province,
        "date": response.get("target_date") or params["target_date"],
        "rule_version": response.get("selected_rule_version") or response.get("rule_version") or params["rule_version"],
        "slot_count": len(summarized_items),
        "summary": summary,
        "items": summarized_items,
        "source": response.get("source") or "",
        "fallback_reason": response.get("fallback_reason") or "",
    }


def query_risk_summary(province: str, date: str, rule_version: str = "auto") -> dict[str, Any]:
    hours = query_risk_hours(province, date, rule_version)
    return {
        **hours,
        "tool": "query_risk_summary",
        "business_summary": {
            "date": hours.get("date"),
            "province": hours.get("province"),
            **(hours.get("summary") if isinstance(hours.get("summary"), dict) else {}),
        },
    }


def query_hour_detail(province: str, date: str, hour: Any = "all", rule_version: str = "auto") -> dict[str, Any]:
    from . import risk_engine_adapter

    timepoint = _normalize_hour(hour)
    if timepoint == "all":
        return query_risk_summary(province, date, rule_version)
    params = {
        "province": province,
        "target_date": _normalize_date(date),
        "timepoint": timepoint,
        "rule_version": _rule_value(rule_version),
        "rule_mode": "global_rule",
    }
    response = risk_engine_adapter.query_risk_real(params)
    item = {}
    items = response.get("items") if isinstance(response.get("items"), list) else []
    if items:
        item = items[0] if isinstance(items[0], dict) else {}
    diagnostics: dict[str, Any] = {}
    try:
        diagnostics_response = risk_engine_adapter.diagnose_risk_real(params)
        diagnostics = diagnostics_response.get("diagnostics") if isinstance(diagnostics_response.get("diagnostics"), dict) else {}
    except Exception as exc:  # noqa: BLE001
        diagnostics = {"fallback_reason": f"{type(exc).__name__}: {exc}"}
    summarized = _item_summary(item) if item else {}
    if diagnostics:
        summarized["diagnostics"] = diagnostics
    return {
        "status": "success" if item else "insufficient_data",
        "tool": "query_hour_detail",
        "province": response.get("province") or province,
        "date": response.get("target_date") or params["target_date"],
        "timepoint": timepoint,
        "rule_version": summarized.get("rule_version") or response.get("rule_version") or params["rule_version"],
        "item": summarized,
        "source": response.get("source") or "",
        "fallback_reason": response.get("fallback_reason") or diagnostics.get("fallback_reason") or "",
    }


def query_backtest(
    province: str,
    start_date: str | None = None,
    end_date: str | None = None,
    rule_version: str = "auto",
) -> dict[str, Any]:
    from . import profit_backtest_replay

    end = _normalize_date(end_date or datetime.now().strftime("%Y-%m-%d"))
    start = _normalize_date(start_date or _date_shift(end, -30))
    result = profit_backtest_replay.run_profit_backtest(
        {
            "province": province,
            "start_date": start,
            "end_date": end,
            "rule_version": _rule_value(rule_version),
            "timepoint": "all",
            "backtest_mode": "current_best_replay",
        }
    )
    return {
        "status": _business_status(str(result.get("status") or "")),
        "tool": "query_backtest",
        "province": province,
        "start_date": start,
        "end_date": end,
        "strategy_name": result.get("strategy_name") or result.get("summary", {}).get("strategy_name"),
        "summary": result.get("summary") or {},
        "actual_window": result.get("actual_window") or result.get("summary", {}).get("actual_window") or {},
        "warnings": result.get("warnings") or [],
    }


def generate_risk_report(province: str, date: str, rule_version: str = "auto") -> dict[str, Any]:
    risk_summary = query_risk_summary(province, date, rule_version)
    try:
        from . import report_data_service

        context = report_data_service.load_report_context(
            {"province": province, "target_date": _normalize_date(date), "timepoint": "all"}
        )
    except Exception as exc:  # noqa: BLE001
        context = {"warning": f"{type(exc).__name__}: {exc}"}
    return {
        "status": "success" if risk_summary.get("status") == "success" else "partial",
        "tool": "generate_risk_report",
        "province": province,
        "date": _normalize_date(date),
        "rule_version": _rule_value(rule_version),
        "report_material": {
            "risk_summary": risk_summary.get("business_summary") or risk_summary.get("summary") or {},
            "top_slots": (risk_summary.get("summary") or {}).get("top_slots") or [],
            "boundary_fields_available": bool((context or {}).get("selected_factors")),
            "boundary_preview": (context or {}).get("selected_factors", [])[:12] if isinstance(context, dict) else [],
        },
        "warning": context.get("warning") if isinstance(context, dict) else "",
    }


TOOL_REGISTRY: dict[str, Callable[..., dict[str, Any]]] = {
    "query_risk_summary": query_risk_summary,
    "query_risk_hours": query_risk_hours,
    "query_hour_detail": query_hour_detail,
    "query_backtest": query_backtest,
    "generate_risk_report": generate_risk_report,
}


def build_agent_state(
    user_message: str,
    current_context: dict[str, Any],
    conversation_history: dict[str, Any] | None,
    *,
    session_id: str,
    memory_used: bool = False,
) -> dict[str, Any]:
    if any(key in current_context for key in ("_explicit_date_in_question", "_explicit_province_in_question", "_explicit_timepoint_in_question")):
        enriched = {**current_context, "question": user_message}
    else:
        enriched = fengxiaoxian_entity_parser.enrich_params_from_question({**current_context, "question": user_message})
    return {
        "session_id": session_id,
        "user_message": user_message,
        "current_context": {
            "province": enriched.get("province") or "宁夏",
            "date": _normalize_date(enriched.get("date") or enriched.get("target_date")),
            "timepoint": _normalize_timepoint(enriched.get("timepoint")),
            "rule_version": _rule_value(enriched.get("rule_version") or "auto"),
            "mode": enriched.get("mode") or "",
            "page_context": enriched.get("page_context") or "dashboard",
            "follow_up_of": enriched.get("follow_up_of") or "",
            "explicit_date": bool(enriched.get("_explicit_date_in_question")),
            "explicit_province": bool(enriched.get("_explicit_province_in_question")),
            "explicit_timepoint": bool(enriched.get("_explicit_timepoint_in_question")),
        },
        "conversation_history": conversation_history or {},
        "memory_used": bool(memory_used),
        "created_at": _now_iso(),
    }


def _agent_plan_system_prompt() -> str:
    return f"""
你是交易风控台的 Agent Planner。你只负责理解问题并规划工具调用，不生成最终业务答案。

工具注册表：
{TOOL_SCHEMAS}

要求：
1. 输出 JSON，不要输出 Markdown。
2. 用户问全日风险、今日风险、风险分为什么高、核心风险等，必须优先调用 query_risk_summary 和 query_risk_hours。
3. 用户明确问某个小时，例如 17点，才调用 query_hour_detail。
4. 用户问“昨天呢”“25号呢”“山东呢”“和昨天比呢”等追问，要结合 conversation_history 和 current_context 解析真实省份、日期、时点。
5. 用户问“和昨天比呢”时，至少规划两个 query_risk_hours：当前上下文日和前一日。
6. 用户问报告，调用 generate_risk_report。
7. 只允许使用工具注册表里的 tool 名称。
8. required_actions 最多 {MAX_TOOL_CALLS} 个。

必须输出：
{{
  "understanding": "用户真实想问什么",
  "target_context": {{"province": "...", "date": "...", "hour": null, "compare_with": null}},
  "required_actions": [
    {{"tool": "query_risk_summary", "args": {{"province": "...", "date": "...", "rule_version": "auto"}}, "reason": "..."}}
  ],
  "answer_goal": "最终回答目标"
}}
""".strip()


def _fallback_plan(state: dict[str, Any], reason: str | None = None) -> dict[str, Any]:
    context = state.get("current_context") or {}
    question = str(state.get("user_message") or "")
    province = context.get("province") or "宁夏"
    date = context.get("date") or datetime.now().strftime("%Y-%m-%d")
    timepoint = context.get("timepoint") or "all"
    rule_version = context.get("rule_version") or "auto"
    history = state.get("conversation_history") if isinstance(state.get("conversation_history"), dict) else {}
    last_context = history.get("last_business_context") if isinstance(history.get("last_business_context"), dict) else {}
    actions: list[dict[str, Any]]
    if any(keyword in question for keyword in ("报告", "日报", "周报", "月报", "生成")):
        actions = [
            {
                "tool": "generate_risk_report",
                "args": {"province": province, "date": date, "rule_version": rule_version},
                "reason": "用户需要生成或查看风险报告素材。",
            }
        ]
    elif any(keyword in question for keyword in ("比", "对比", "比较")) and last_context.get("date") and str(last_context.get("date")) != str(date):
        base_date = str(last_context.get("date"))
        actions = [
            {
                "tool": "query_risk_hours",
                "args": {"province": province, "date": base_date, "rule_version": rule_version},
                "reason": "对比问题需要查询当前上下文日期的 24 点风险结构。",
            },
            {
                "tool": "query_risk_hours",
                "args": {"province": province, "date": date, "rule_version": rule_version},
                "reason": "对比问题需要查询用户追问日期的 24 点风险结构。",
            },
        ]
    elif timepoint != "all" and context.get("explicit_timepoint"):
        actions = [
            {
                "tool": "query_hour_detail",
                "args": {"province": province, "date": date, "hour": timepoint, "rule_version": rule_version},
                "reason": "用户明确询问单一时点。",
            }
        ]
    else:
        actions = [
            {
                "tool": "query_risk_summary",
                "args": {"province": province, "date": date, "rule_version": rule_version},
                "reason": "回答全日风险问题需要先查询全日摘要。",
            },
            {
                "tool": "query_risk_hours",
                "args": {"province": province, "date": date, "rule_version": rule_version},
                "reason": "回答全日风险问题需要 24 点明细作为证据。",
            },
        ]
    return {
        "understanding": "LLM 规划不可用，按当前上下文选择最小必要工具。",
        "target_context": {"province": province, "date": date, "hour": None if timepoint == "all" else timepoint, "compare_with": None},
        "required_actions": actions,
        "answer_goal": "基于工具返回结果回答用户问题；如果数据不足，明确说明缺口。",
        "planner_source": "fallback",
        "planner_error": reason or "",
    }


def llm_plan(state: dict[str, Any], previous_observation: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = {
        "user_message": state.get("user_message"),
        "current_context": state.get("current_context"),
        "conversation_history": state.get("conversation_history"),
        "previous_observation": previous_observation or {},
    }
    result = fengxiaoxian_llm.call_structured_json(
        task_name="fengxiaoxian_agent_plan",
        system_prompt=_agent_plan_system_prompt(),
        payload=payload,
    )
    if not result.get("success"):
        plan = _fallback_plan(state, str(result.get("error") or result.get("llm_skip_reason") or "LLM 规划失败"))
        plan["_llm_result"] = result
        return plan
    content = result.get("content") if isinstance(result.get("content"), dict) else {}
    actions = content.get("required_actions") if isinstance(content.get("required_actions"), list) else []
    content["required_actions"] = actions[:MAX_TOOL_CALLS]
    content["planner_source"] = "llm"
    content["_llm_result"] = result
    return content


def _normalize_tool_name(tool: Any) -> str:
    name = str(tool or "").strip()
    return TOOL_ALIASES.get(name, name)


def _normalize_tool_args(tool: str, args: Any, state: dict[str, Any]) -> dict[str, Any]:
    context = state.get("current_context") or {}
    raw = dict(args) if isinstance(args, dict) else {}
    province = raw.get("province") or context.get("province") or "宁夏"
    date = raw.get("date") or raw.get("target_date") or context.get("date") or datetime.now().strftime("%Y-%m-%d")
    rule_version = raw.get("rule_version") or context.get("rule_version") or "auto"
    if tool == "query_backtest":
        end_date = raw.get("end_date") or date
        start_date = raw.get("start_date") or _date_shift(str(end_date), -30)
        return {
            "province": province,
            "start_date": _normalize_date(start_date),
            "end_date": _normalize_date(end_date),
            "rule_version": _rule_value(rule_version),
        }
    if tool == "query_hour_detail":
        hour = raw.get("hour") or raw.get("timepoint") or raw.get("slot") or context.get("timepoint") or "all"
        return {"province": province, "date": _normalize_date(date), "hour": _normalize_hour(hour), "rule_version": _rule_value(rule_version)}
    return {"province": province, "date": _normalize_date(date), "rule_version": _rule_value(rule_version)}


def execute_tools(plan: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    actions = plan.get("required_actions") if isinstance(plan.get("required_actions"), list) else []
    called: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for action in actions[:MAX_TOOL_CALLS]:
        if not isinstance(action, dict):
            continue
        tool = _normalize_tool_name(action.get("tool"))
        if tool not in TOOL_REGISTRY:
            called.append(
                {
                    "tool": tool,
                    "args": action.get("args") or {},
                    "reason": action.get("reason") or "",
                    "status": "failed",
                    "error": "工具未注册",
                    "result": {},
                }
            )
            continue
        args = _normalize_tool_args(tool, action.get("args") or {}, state)
        dedupe_key = (tool, str(sorted(args.items())))
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        try:
            result = TOOL_REGISTRY[tool](**args)
            status = _business_status(str(result.get("status") or "success"))
            called.append(
                {
                    "tool": tool,
                    "args": args,
                    "reason": action.get("reason") or "",
                    "status": status,
                    "result": result,
                }
            )
        except Exception as exc:  # noqa: BLE001
            called.append(
                {
                    "tool": tool,
                    "args": args,
                    "reason": action.get("reason") or "",
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "result": {},
                }
            )
    return called


def observe(state: dict[str, Any], tools_called: list[dict[str, Any]]) -> dict[str, Any]:
    context = state.get("current_context") or {}
    meta: dict[str, Any] = {
        "tool_count": len(tools_called),
        "success_count": sum(1 for call in tools_called if call.get("status") in {"success", "partial"}),
        "failed_count": sum(1 for call in tools_called if call.get("status") == "failed"),
        "insufficient_count": sum(1 for call in tools_called if call.get("status") == "insufficient_data"),
        "mismatches": [],
        "enough_data": False,
    }
    for call in tools_called:
        result = call.get("result") if isinstance(call.get("result"), dict) else {}
        args = call.get("args") if isinstance(call.get("args"), dict) else {}
        expected_province = args.get("province") or context.get("province")
        expected_date = args.get("date") or args.get("target_date") or context.get("date")
        if result.get("province") and expected_province and str(result.get("province")) != str(expected_province):
            meta["mismatches"].append({"tool": call.get("tool"), "field": "province", "expected": expected_province, "actual": result.get("province")})
        result_date = result.get("date") or result.get("target_date")
        if result_date and expected_date and str(result_date) != str(expected_date) and call.get("tool") != "query_backtest":
            meta["mismatches"].append({"tool": call.get("tool"), "field": "date", "expected": expected_date, "actual": result_date})
        if call.get("status") in {"success", "partial"}:
            if result.get("items") or result.get("summary") or result.get("business_summary") or result.get("item") or result.get("report_material"):
                meta["enough_data"] = True
    return {
        "validation_passed": len(meta["mismatches"]) == 0,
        "enough_data": bool(meta["enough_data"]),
        "tool_results_meta": meta,
    }


def _final_answer_system_prompt() -> str:
    return """
你是“风小险”，一名资深电力交易分析师和风险经理。你必须基于工具返回的数据进行分析、归因、解释和建议。

硬性要求：
1. 只使用 tool_results 和 context 中的数据，不允许编造缺失数据。
2. 不重新计算正负价差概率，不修改规则，不输出确定性交易指令。
3. 用户问全日问题时，必须回答全日结构，不要默认回答 00:00。
4. 用户问追问时，要尊重 target_context 中解析出的省份、日期、时点。
5. 不要展示“分析计划”或工具调用过程。
6. 不要直接复述表格字段，要先给结论，再解释原因、证据、建议和可信度。
7. 数据不足时明确说数据不足，并说明缺哪类数据；不要说“建议重点关注：暂无”。
8. 如果样本数为 0 或样本不足，不要把 50%/50% 解释为真实中性概率，只能说明“样本不足，暂不形成有效方向判断”。

输出 JSON：
{
  "answer": "中文自然语言回答",
  "confidence": "high|medium|low",
  "answer_type": "risk_explanation|focus_slots|hour_detail|comparison|report|fallback",
  "evidence": [{"title": "依据", "summary": "证据摘要"}],
  "warning": "风险提示",
  "related_slots": ["17:00"]
}
""".strip()


def _fallback_final_answer(state: dict[str, Any], observation: dict[str, Any], tools_called: list[dict[str, Any]], reason: str | None = None) -> dict[str, Any]:
    context = state.get("current_context") or {}
    successful = [call for call in tools_called if call.get("status") in {"success", "partial"}]
    if not successful:
        answer = (
            f"我查到当前上下文是 {context.get('province')} {context.get('date')} "
            f"{context.get('timepoint') or '全日'}，但工具没有返回足够的风险结果。"
            "请确认该省份、日期和时点是否已有数据。"
        )
        return {
            "source": "template",
            "answer": answer,
            "confidence": "low",
            "answer_type": "fallback",
            "evidence": [],
            "warning": reason or "当前数据不足，暂无法给出确定判断。",
            "llm_called": False,
            "llm_skip_reason": reason,
            "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "llm_prompt": {},
            "llm_response": {},
            "related_slots": [],
        }
    if len(successful) >= 2 and all(call.get("tool") == "query_risk_hours" for call in successful[:2]):
        first = successful[0].get("result") or {}
        second = successful[1].get("result") or {}
        first_summary = first.get("summary") if isinstance(first.get("summary"), dict) else {}
        second_summary = second.get("summary") if isinstance(second.get("summary"), dict) else {}
        answer = (
            f"已对比 {first.get('province') or context.get('province')} "
            f"{first.get('date') or '--'} 与 {second.get('date') or '--'} 的全日风险结果。"
            f"{first.get('date') or '前一日'} 返回 {first_summary.get('slot_count', first.get('slot_count', '--'))} 个时点，"
            f"高风险时段 {first_summary.get('high_risk_slots_count', '--')} 个；"
            f"{second.get('date') or '对比日'} 返回 {second_summary.get('slot_count', second.get('slot_count', '--'))} 个时点，"
            f"高风险时段 {second_summary.get('high_risk_slots_count', '--')} 个。"
        )
        if int(first_summary.get("slot_count") or 0) < 12 or int(second_summary.get("slot_count") or 0) < 12:
            answer += "由于至少一天的全日时点不完整，当前只能做数据完整性层面的对比，暂不输出完整风险趋势结论。"
        return {
            "source": "template",
            "answer": answer,
            "confidence": "low" if int(first_summary.get("slot_count") or 0) < 12 or int(second_summary.get("slot_count") or 0) < 12 else "medium",
            "answer_type": "comparison",
            "evidence": [
                {"title": str(first.get("date") or "第一天"), "summary": f"时点 {first_summary.get('slot_count', '--')} 个，高风险 {first_summary.get('high_risk_slots_count', '--')} 个。"},
                {"title": str(second.get("date") or "第二天"), "summary": f"时点 {second_summary.get('slot_count', '--')} 个，高风险 {second_summary.get('high_risk_slots_count', '--')} 个。"},
            ],
            "warning": reason or "LLM 当前不可用，已使用基础对比整理回答。",
            "llm_called": False,
            "llm_skip_reason": reason,
            "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "llm_prompt": {},
            "llm_response": {},
            "related_slots": [],
        }
    result = successful[0].get("result") or {}
    if result.get("report_material") or successful[0].get("tool") == "generate_risk_report":
        material = result.get("report_material") if isinstance(result.get("report_material"), dict) else {}
        risk_summary = material.get("risk_summary") if isinstance(material.get("risk_summary"), dict) else {}
        top_slots = material.get("top_slots") if isinstance(material.get("top_slots"), list) else []
        slot_count = int(risk_summary.get("slot_count") or 0)
        answer = (
            f"{context.get('province')} {context.get('date')} 的风险日报素材已查询。"
            f"当前可用时点数为 {slot_count}，重点时段素材 {len(top_slots)} 条。"
        )
        if slot_count < 12:
            answer += "由于全日时点数据不完整，暂不建议生成正式日报结论；请先确认全日风险结果是否已生成。"
        else:
            answer += "可以基于这些素材组织今日风险概览、重点时段、样本诊断和边界条件说明。"
        return {
            "source": "template",
            "answer": answer,
            "confidence": "medium" if slot_count >= 12 else "low",
            "answer_type": "report",
            "evidence": [{"title": "日报素材", "summary": f"风险时点 {slot_count} 个，重点时段素材 {len(top_slots)} 条。"}],
            "warning": reason or result.get("warning") or "当前为基础整理结果。",
            "llm_called": False,
            "llm_skip_reason": reason,
            "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "llm_prompt": {},
            "llm_response": {},
            "related_slots": [],
        }
    if result.get("item") or successful[0].get("tool") == "query_hour_detail":
        item = result.get("item") if isinstance(result.get("item"), dict) else {}
        if not item:
            return {
                "source": "template",
                "answer": (
                    f"我查到当前上下文是 {context.get('province')} {context.get('date')} "
                    f"{context.get('timepoint')}，但该时点没有返回可解释的风险详情。"
                ),
                "confidence": "low",
                "answer_type": "fallback",
                "evidence": [],
                "warning": reason or "单时点数据不足。",
                "llm_called": False,
                "llm_skip_reason": reason,
                "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                "llm_prompt": {},
                "llm_response": {},
                "related_slots": [],
            }
        tags = "、".join(item.get("reason_tags") or []) or "暂无明确标签"
        try:
            sample_count = int(item.get("sample_count") or 0)
        except (TypeError, ValueError):
            sample_count = 0
        probability_text = (
            "样本不足，当前概率不作为有效方向依据，"
            if sample_count <= 0 or item.get("direction_label") == "样本不足"
            else f"正价差概率 {item.get('prob_positive', '--')}，负价差概率 {item.get('prob_negative', '--')}，"
        )
        answer = (
            f"{context.get('province')} {context.get('date')} {item.get('timepoint') or context.get('timepoint')} "
            f"的方向判断为{item.get('direction_label') or item.get('direction_level') or '待判断'}。"
            f"{probability_text}样本数 {item.get('sample_count', '--')}，可信度 {item.get('confidence') or '--'}。"
            f"当前原因标签：{tags}。"
        )
        return {
            "source": "template",
            "answer": answer,
            "confidence": "medium" if item else "low",
            "answer_type": "fallback",
            "evidence": [{"title": "时点风险详情", "summary": f"已查询 {item.get('timepoint') or context.get('timepoint')} 的概率、样本和原因标签。"}],
            "warning": reason or "LLM 当前不可用，已使用基础整理回答。",
            "llm_called": False,
            "llm_skip_reason": reason,
            "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "llm_prompt": {},
            "llm_response": {},
            "related_slots": [str(item.get("timepoint") or context.get("timepoint") or "")],
        }
    summary = result.get("summary") or result.get("business_summary") or {}
    top_slots = summary.get("top_slots") or summary.get("recommended_slots") or []
    slot_count = int(summary.get("slot_count") or result.get("slot_count") or 0)
    if (context.get("timepoint") or "all") == "all" and slot_count < 12:
        return {
            "source": "template",
            "answer": (
                f"我查到当前上下文是 {context.get('province')} {context.get('date')} 全日，"
                f"但本次工具只返回 {slot_count} 个时点，无法形成完整 24 时点风险归因。"
                "建议先确认该日期的全日风险结果是否已生成，或改查具体时点。"
            ),
            "confidence": "low",
            "answer_type": "fallback",
            "evidence": [{"title": "数据完整性", "summary": f"全日问题需要 24 个时点，本次仅返回 {slot_count} 个。"}],
            "warning": reason or "全日数据不足，暂不输出重点时段建议。",
            "llm_called": False,
            "llm_skip_reason": reason,
            "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "llm_prompt": {},
            "llm_response": {},
            "related_slots": [],
        }
    if top_slots and isinstance(top_slots[0], dict):
        slot_text = "、".join(str(item.get("timepoint") or "") for item in top_slots[:5] if item.get("timepoint"))
    else:
        slot_text = "、".join(str(item) for item in top_slots[:5])
    answer = (
        f"{context.get('province')} {context.get('date')} 的风险结果已返回。"
        f"全日共 {slot_count or '--'} 个时点，"
        f"高风险时段约 {summary.get('high_risk_slots_count', '--')} 个。"
    )
    if slot_text:
        answer += f"建议优先复核 {slot_text}。"
    answer += "当前为基础整理结果，建议结合页面明细继续查看样本与边界条件。"
    return {
        "source": "template",
        "answer": answer,
        "confidence": "medium",
        "answer_type": "fallback",
        "evidence": [{"title": "工具结果", "summary": f"已返回 {len(successful)} 个可用查询结果。"}],
        "warning": reason or "LLM 当前不可用，已使用基础整理回答。",
        "llm_called": False,
        "llm_skip_reason": reason,
        "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "llm_prompt": {},
        "llm_response": {},
        "related_slots": [],
    }


def final_answer(state: dict[str, Any], plan: dict[str, Any], tools_called: list[dict[str, Any]], observation: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "user_message": state.get("user_message"),
        "target_context": plan.get("target_context") or state.get("current_context"),
        "answer_goal": plan.get("answer_goal"),
        "context": state.get("current_context"),
        "conversation_history": state.get("conversation_history"),
        "tool_results": [
            {
                "tool": call.get("tool"),
                "args": call.get("args"),
                "status": call.get("status"),
                "reason": call.get("reason"),
                "error": call.get("error"),
                "result": call.get("result"),
            }
            for call in tools_called
        ],
        "observation": observation,
    }
    result = fengxiaoxian_llm.call_structured_json(
        task_name="fengxiaoxian_agent_final_answer",
        system_prompt=_final_answer_system_prompt(),
        payload=payload,
    )
    if not result.get("success"):
        fallback = _fallback_final_answer(
            state,
            observation,
            tools_called,
            str(result.get("error") or result.get("llm_skip_reason") or "LLM 最终回答失败"),
        )
        fallback["llm_called"] = bool(result.get("llm_called"))
        fallback["llm_prompt"] = result.get("llm_prompt") or {}
        fallback["llm_response"] = result.get("llm_response") or {}
        fallback["token_usage"] = result.get("token_usage") or fallback["token_usage"]
        fallback["llm_fallback_reason"] = result.get("error") or result.get("llm_skip_reason")
        return fallback
    content = result.get("content") if isinstance(result.get("content"), dict) else {}
    answer = str(content.get("answer") or "").strip()
    if not answer:
        fallback = _fallback_final_answer(state, observation, tools_called, "LLM 返回空回答")
        fallback["llm_called"] = True
        fallback["llm_prompt"] = result.get("llm_prompt") or {}
        fallback["llm_response"] = result.get("llm_response") or {}
        fallback["token_usage"] = result.get("token_usage") or fallback["token_usage"]
        fallback["llm_fallback_reason"] = "LLM 返回空回答"
        return fallback
    confidence = str(content.get("confidence") or "medium")
    if confidence not in {"high", "medium", "low"}:
        confidence = "medium"
    evidence = content.get("evidence") if isinstance(content.get("evidence"), list) else []
    related_slots = content.get("related_slots") if isinstance(content.get("related_slots"), list) else []
    return {
        "source": "llm",
        "answer": answer,
        "confidence": confidence,
        "answer_type": str(content.get("answer_type") or "risk_explanation"),
        "evidence": evidence[:8],
        "warning": str(content.get("warning") or "以上为风险辅助分析，不直接替代人工交易决策。"),
        "llm_called": True,
        "llm_skip_reason": None,
        "llm_fallback_reason": None,
        "token_usage": result.get("token_usage") or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "llm_prompt": result.get("llm_prompt") or {},
        "llm_response": result.get("llm_response") or {},
        "related_slots": [str(slot) for slot in related_slots[:8]],
    }


def _selected_tools(tools_called: list[dict[str, Any]]) -> list[str]:
    return [str(call.get("tool") or "") for call in tools_called if call.get("tool")]


def _aggregate_usage(*items: dict[str, Any]) -> dict[str, int]:
    return fengxiaoxian_llm.combine_usage(*(item.get("token_usage") for item in items if isinstance(item, dict)))


def run_fengxiaoxian_agent(
    user_message: str,
    current_context: dict[str, Any],
    conversation_history: dict[str, Any] | None = None,
    *,
    session_id: str | None = None,
    memory_used: bool = False,
) -> dict[str, Any]:
    session_id = session_id or str(current_context.get("session_id") or f"fx-session-{uuid.uuid4().hex[:16]}")
    state = build_agent_state(
        user_message,
        current_context,
        conversation_history or {},
        session_id=session_id,
        memory_used=memory_used,
    )
    context = state["current_context"]
    runtime_store.save_fengxiaoxian_message(
        {
            "session_id": session_id,
            "page_context": context.get("page_context"),
            "province": context.get("province"),
            "date": context.get("date"),
            "timepoint": context.get("timepoint"),
            "intent": "",
            "role": "user",
            "content": user_message,
        }
    )

    if SAFETY_PATTERN.search(user_message):
        answer = "这个问题涉及密钥、密码或连接信息，我不能展示或推断敏感配置。可以继续问我风险、回测、规则或报告相关问题。"
        response = {
            "answer": answer,
            "answer_type": "safety",
            "confidence": "high",
            "evidence": [],
            "warning": "已拦截敏感信息请求。",
            "source": "template",
            "final_answer_source": "safety",
            "llm_called": False,
            "llm_skip_reason": "安全护栏拦截",
            "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "session_id": session_id,
            "intent": "safety",
            "tool_used": "none",
            "tool_status": "skipped",
            "selected_tools": [],
            "resolved_context": context,
            "analysis_plan": {},
            "memory_used": memory_used,
            "memory_turn_count": int((conversation_history or {}).get("turn_count") or 0),
            "memory_scope": (conversation_history or {}).get("memory_scope"),
            "follow_up_of": context.get("follow_up_of"),
        }
        runtime_store.save_fengxiaoxian_agent_trace(
            {
                "session_id": session_id,
                "user_message": user_message,
                "current_context": context,
                "llm_plan": {},
                "tools_called": [],
                "tool_results_meta": {},
                "reflection_steps": [],
                "validation_passed": True,
                "llm_called": False,
                "final_answer_source": "safety",
                "token_usage": response["token_usage"],
            }
        )
        return response

    first_plan = llm_plan(state)
    plan = first_plan
    plan_llm_result = first_plan.get("_llm_result") if isinstance(first_plan.get("_llm_result"), dict) else {}
    tools_called = execute_tools(plan, state)
    observation = observe(state, tools_called)
    reflection_steps: list[dict[str, Any]] = []

    loop_count = 1
    while loop_count < MAX_AGENT_LOOPS and not observation.get("enough_data") and plan.get("planner_source") == "llm":
        reflection_plan = llm_plan(state, previous_observation=observation)
        reflection_steps.append(
            {
                "loop": loop_count,
                "reason": "数据不足，重新规划工具调用。",
                "plan": {key: value for key, value in reflection_plan.items() if key != "_llm_result"},
            }
        )
        more_tools = execute_tools(reflection_plan, state)
        tools_called.extend(more_tools)
        observation = observe(state, tools_called)
        loop_count += 1
        if reflection_plan.get("planner_source") == "llm":
            plan = reflection_plan
        else:
            break

    answer_result = final_answer(state, plan, tools_called, observation)
    combined_usage = _aggregate_usage(plan_llm_result, answer_result)
    final_answer_source = "llm_with_tool" if answer_result.get("source") == "llm" else "fallback"
    intent = str((plan.get("answer_goal") or "").strip() or "agent")
    response = {
        "answer": answer_result.get("answer"),
        "answer_type": answer_result.get("answer_type") or "risk_explanation",
        "confidence": answer_result.get("confidence") or "medium",
        "related_slots": answer_result.get("related_slots") or [],
        "evidence": answer_result.get("evidence") or [],
        "table": None,
        "chart_result": None,
        "warning": answer_result.get("warning"),
        "source": answer_result.get("source") or "template",
        "final_answer_source": final_answer_source,
        "llm_fallback_reason": answer_result.get("llm_fallback_reason") or plan_llm_result.get("error"),
        "llm_called": bool(plan_llm_result.get("llm_called") or answer_result.get("llm_called")),
        "llm_plan_called": bool(plan_llm_result.get("llm_called")),
        "llm_answer_called": bool(answer_result.get("llm_called")),
        "llm_skip_reason": answer_result.get("llm_skip_reason") or plan_llm_result.get("llm_skip_reason"),
        "token_usage": combined_usage,
        "session_id": session_id,
        "intent": intent,
        "tool_used": ",".join(_selected_tools(tools_called)) or "none",
        "tool_status": "success" if observation.get("enough_data") else "insufficient_data",
        "tool_result_status": observation.get("tool_results_meta", {}).get("success_count"),
        "matched_keywords": [],
        "selected_tools": _selected_tools(tools_called),
        "resolved_context": context,
        "analysis_plan": {
            "plan_id": f"fx-agent-plan-{uuid.uuid4().hex[:10]}",
            "title": "智能分析路径",
            "objective": plan.get("answer_goal") or "",
            "tools": _selected_tools(tools_called),
            "steps": [
                {"tool": call.get("tool"), "reason": call.get("reason"), "status": call.get("status")}
                for call in tools_called
            ],
            "planner_source": plan.get("planner_source") or "llm",
        },
        "memory_used": memory_used,
        "memory_turn_count": int((conversation_history or {}).get("turn_count") or 0),
        "memory_scope": (conversation_history or {}).get("memory_scope"),
        "follow_up_of": context.get("follow_up_of"),
    }

    runtime_store.save_fengxiaoxian_message(
        {
            "session_id": session_id,
            "page_context": context.get("page_context"),
            "province": context.get("province"),
            "date": context.get("date"),
            "timepoint": context.get("timepoint"),
            "intent": intent,
            "tool_used": response.get("tool_used"),
            "tool_status": response.get("tool_status"),
            "role": "assistant",
            "content": response.get("answer"),
            "answer_type": response.get("answer_type"),
            "evidence": response.get("evidence") or [],
        }
    )
    trace_payload = {
        "session_id": session_id,
        "user_message": user_message,
        "current_context": context,
        "llm_plan": {key: value for key, value in plan.items() if key != "_llm_result"},
        "tools_called": [
            {
                "tool": call.get("tool"),
                "args": call.get("args"),
                "reason": call.get("reason"),
                "status": call.get("status"),
                "error": call.get("error"),
            }
            for call in tools_called
        ],
        "tool_results_meta": observation.get("tool_results_meta") or {},
        "reflection_steps": reflection_steps,
        "validation_passed": bool(observation.get("validation_passed")),
        "llm_called": response.get("llm_called"),
        "final_answer_source": final_answer_source,
        "token_usage": combined_usage,
    }
    runtime_store.save_fengxiaoxian_agent_trace(trace_payload)
    runtime_store.save_fengxiaoxian_llm_trace(
        {
            "session_id": session_id,
            "user_message": user_message,
            "resolved_context": context,
            "selected_intent": intent,
            "selected_tools": response.get("selected_tools") or [],
            "tool_status": response.get("tool_status"),
            "llm_called": response.get("llm_called"),
            "llm_prompt": {
                "plan": plan_llm_result.get("llm_prompt") or {},
                "answer": answer_result.get("llm_prompt") or {},
            },
            "llm_response": {
                "plan": plan_llm_result.get("llm_response") or {},
                "answer": answer_result.get("llm_response") or {},
            },
            "final_answer_source": final_answer_source,
            "llm_fallback_reason": response.get("llm_fallback_reason") or response.get("llm_skip_reason"),
            "token_usage": combined_usage,
        }
    )

    print(f"[FengXiaoxianAgent] user_message={user_message}")
    print(f"[FengXiaoxianAgent] current_context={context}")
    print(f"[FengXiaoxianAgent] planner_source={plan.get('planner_source')} tools={response.get('selected_tools')}")
    print(f"[FengXiaoxianAgent] observation={observation.get('tool_results_meta')}")
    print(f"[FengXiaoxianAgent] llm_called={response.get('llm_called')} final_answer_source={final_answer_source}")
    print(f"[FengXiaoxianAgent] token_usage={combined_usage}")
    return response
