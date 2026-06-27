from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from . import (
    analysis_tools,
    error_monitor,
    evidence_store,
    fengxiaoxian_boundary_tool,
    harness_adapter,
    market_event_store,
    profit_backtest_replay,
    report_data_service,
    risk_engine_adapter,
    runtime_store,
)

FOCUS_INTENTS = {"focus_slots", "recommendation", "report_summary"}


def _date_days_ago(date_text: str, days: int) -> str:
    base = datetime.strptime(str(date_text).replace("/", "-")[:10], "%Y-%m-%d")
    return (base - timedelta(days=days)).strftime("%Y-%m-%d")


def _field_label_and_key(question: str) -> tuple[str, str]:
    mappings = [
        ("日前竞价空间", "bidding_space_mw"),
        ("竞价空间", "bidding_space_mw"),
        ("日前价格", "dayahead_price"),
        ("实时价格", "realtime_price"),
        ("负荷", "load_forecast_mw"),
        ("新能源", "new_energy_forecast_mw"),
        ("联络线", "interchange_forecast_mw"),
        ("风速", "weather_wind_speed"),
        ("降水", "precipitation"),
        ("短波辐射", "shortwave_radiation"),
        ("短波", "shortwave_radiation"),
        ("温度", "temperature_unavailable"),
    ]
    for label, key in mappings:
        if label in question:
            return label, key
    return "关键指标", "bidding_space_mw"


def _greeting(params: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "available",
        "summary": "你好，我是风小险，可以帮你查看价差风险、重点时点、边界条件、规则历史表现和市场事件。",
        "available_topics": ["价差风险", "重点时点", "边界条件", "规则表现", "收益回测", "市场事件"],
        "context": {
            "province": params.get("province"),
            "date": params.get("date"),
            "timepoint": params.get("timepoint"),
        },
        "evidence": [
            {
                "title": "能力范围",
                "summary": "风小险只基于当前系统结果做业务化说明，不替代人工交易决策。",
            }
        ],
    }


def _value_text(value: Any, key: str) -> str:
    if value is None:
        return "暂无数据"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    unit = ""
    if key.endswith("_mw"):
        unit = " MW"
    elif key == "weather_wind_speed":
        unit = " m/s"
    elif key == "precipitation":
        unit = " mm"
    elif key == "shortwave_radiation":
        unit = " W/m²"
    elif "price" in key:
        unit = " 元/MWh"
    return f"{number:,.2f}{unit}"


def _percent(value: Any) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value) * 100:.0f}%"
    except (TypeError, ValueError):
        return str(value)


def _direction_bucket(item: dict[str, Any]) -> str:
    level = str(item.get("direction_level") or "")
    action = str(item.get("action_suggestion") or "")
    confidence = str(item.get("confidence") or "")
    sample_count = int(item.get("sample_count") or 0)
    if sample_count < 20 or confidence == "低":
        return "low_confidence"
    if level in {"强正向", "强负向"}:
        return "recommended"
    if "积极" in action or level in {"弱正向", "弱负向"}:
        return "caution"
    return "observe"


def _summarize_focus_slots(items: list[dict[str, Any]]) -> dict[str, Any]:
    positive = [item for item in items if str(item.get("direction_level") or "").endswith("正向")]
    negative = [item for item in items if str(item.get("direction_level") or "").endswith("负向")]
    neutral = [item for item in items if item.get("direction_level") == "中性"]
    low = [item for item in items if int(item.get("sample_count") or 0) < 20 or item.get("confidence") == "低"]
    high_risk = [item for item in items if float(item.get("risk_score") or 0) >= 70]
    recommended: list[str] = []
    caution: list[str] = []
    avoid_or_observe: list[str] = []
    for item in items:
        timepoint = str(item.get("timepoint") or "")
        if not timepoint:
            continue
        bucket = _direction_bucket(item)
        action = str(item.get("action_suggestion") or "")
        level = str(item.get("direction_level") or "")
        if bucket == "recommended":
            recommended.append(timepoint)
        elif bucket == "caution":
            caution.append(timepoint)
        elif "规避" in action or level in {"强负向", "弱负向", "中性"} or bucket == "low_confidence":
            avoid_or_observe.append(timepoint)
    return {
        "positive_slots_count": len(positive),
        "negative_slots_count": len(negative),
        "neutral_slots_count": len(neutral),
        "low_confidence_slots_count": len(low),
        "high_risk_slots_count": len(high_risk),
        "top_risk_slots": [
            str(item.get("timepoint") or "")
            for item in sorted(items, key=lambda row: float(row.get("risk_score") or 0), reverse=True)
            if item.get("timepoint")
        ][:8],
        "recommended_slots": recommended[:8],
        "caution_slots": caution[:8],
        "avoid_or_observe_slots": avoid_or_observe[:10],
    }


def _risk_items_table(items: list[dict[str, Any]]) -> dict[str, Any]:
    rows = []
    for item in items[:24]:
        rows.append(
            {
                "时点": item.get("timepoint"),
                "风险分": item.get("risk_score"),
                "风险等级": item.get("risk_level"),
                "方向判断": item.get("direction") or item.get("direction_level"),
                "正价差概率": _percent(item.get("prob_positive")),
                "负价差概率": _percent(item.get("prob_negative")),
                "可信度": item.get("confidence"),
                "建议": item.get("recommendation") or item.get("action_suggestion"),
                "原因标签": "、".join(item.get("reason_tags") or []) or "-",
            }
        )
    return {"columns": ["时点", "风险分", "风险等级", "方向判断", "正价差概率", "负价差概率", "可信度", "建议", "原因标签"], "rows": rows}


def _actual_price_rows(province: str, target_date: str, timepoint: str) -> list[dict[str, Any]]:
    if timepoint == "all":
        timepoints = [f"{hour:02d}:00" for hour in range(24)]
    else:
        timepoints = [timepoint]
    rows = []
    for tp in timepoints:
        actual = error_monitor.get_actual_outcome({"province": province, "target_date": target_date, "timepoint": tp})
        rows.append(
            {
                "timepoint": tp,
                "dayahead_price": actual.get("dayahead_price"),
                "realtime_price": actual.get("realtime_price"),
                "actual_spread": actual.get("actual_spread"),
            }
        )
    return rows


def _data_query(question: str, params: dict[str, Any]) -> dict[str, Any]:
    province = params["province"]
    target_date = params["date"]
    timepoint = params["timepoint"]
    label, key = _field_label_and_key(question)
    if key == "temperature_unavailable":
        return {
            "status": "insufficient_data",
            "summary": "当前气象口径只接入风速、降水和短波辐射，暂未接入温度字段。",
            "evidence": [{"title": "气象口径", "summary": "已接入 ENS 风速、降水和短波辐射。"}],
        }
    if key in {"dayahead_price", "realtime_price"}:
        rows = _actual_price_rows(province, target_date, timepoint)
        data_rows = [
            {"时点": row["timepoint"], "日前价格": row["dayahead_price"], "实时价格": row["realtime_price"], "价差": row["actual_spread"]}
            for row in rows
        ]
        available = [row for row in data_rows if row["日前价格"] is not None or row["实时价格"] is not None]
        return {
            "status": "available" if available else "insufficient_data",
            "summary": f"已查询 {province} {target_date} {label}。" if available else "当前未读取到对应真实价格。",
            "table": {"columns": ["时点", "日前价格", "实时价格", "价差"], "rows": data_rows[:24]},
            "evidence": [{"title": "真实价格", "summary": "来自现有日前/实时价格读取能力。"}],
        }
    try:
        context = report_data_service.load_report_context(
            {"province": province, "target_date": target_date, "timepoint": timepoint}
        )
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "error",
            "summary": f"当前未能读取{label}，请稍后重试或核验该省份数据口径。",
            "warning": f"{type(exc).__name__}: {exc}",
        }
    factors = context.get("selected_factors") or []
    rows = [{"时点": item.get("timepoint"), label: item.get(key)} for item in factors]
    available_values = [row[label] for row in rows if row.get(label) is not None]
    if not available_values:
        return {
            "status": "insufficient_data",
            "summary": f"{province} {target_date} 当前未读取到{label}数据。",
            "table": {"columns": ["时点", label], "rows": rows[:24]},
            "evidence": [{"title": "边界条件", "summary": "已查询现有边界条件和气象上下文。"}],
        }
    if timepoint != "all" and rows:
        summary = f"{province} {target_date} {timepoint} 的{label}为 {_value_text(rows[0].get(label), key)}。"
    else:
        numeric_rows = [
            (str(row.get("时点") or ""), float(row[label]))
            for row in rows
            if isinstance(row.get(label), (int, float))
        ]
        numbers = [value for _, value in numeric_rows]
        max_point = max(numeric_rows, key=lambda item: item[1]) if numeric_rows else None
        min_point = min(numeric_rows, key=lambda item: item[1]) if numeric_rows else None
        summary = (
            f"{province} {target_date} {label}已返回 {len(available_values)} 个可用时点；"
            f"均值约 {_value_text(sum(numbers) / len(numbers), key)}，"
            f"最高出现在 {max_point[0]}（{_value_text(max_point[1], key)}），"
            f"最低出现在 {min_point[0]}（{_value_text(min_point[1], key)}）。"
            if numbers
            else f"{province} {target_date} {label}已返回。"
        )
    return {
        "status": "available",
        "summary": summary,
        "metric": key,
        "metric_label": label,
        "available_timepoint_count": len(available_values),
        "table": {"columns": ["时点", label], "rows": rows[:24]},
        "evidence": [{"title": "边界条件", "summary": "来自当前省份已接入的边界条件/气象数据。"}],
    }


def _risk_query(params: dict[str, Any]) -> dict[str, Any]:
    response = risk_engine_adapter.query_risk_real(
        {
            "province": params["province"],
            "target_date": params["date"],
            "timepoint": params["timepoint"],
            "rule_version": "auto",
        }
    )
    items = response.get("items") or []
    return {"status": "available" if items else "insufficient_data", "risk": response, "items": items}


def _focus_slots(params: dict[str, Any]) -> dict[str, Any]:
    risk = _risk_query({**params, "timepoint": "all"})
    items = risk.get("items") or []
    if not items:
        return {
            **risk,
            "status": "insufficient_data",
            "summary": "当前没有读取到 24 时点风险结果，暂无法判断重点关注时点。",
        }
    summary = _summarize_focus_slots(items)
    recommended = "、".join(summary["recommended_slots"]) or "暂无"
    top_risk = "、".join(summary["top_risk_slots"][:8]) or "暂无"
    caution = "、".join(summary["caution_slots"]) or "暂无"
    observe = "、".join(summary["avoid_or_observe_slots"][:8]) or "暂无"
    return {
        **risk,
        "status": "available",
        "summary": (
            f"从 {params['province']} {params['date']} 的 24 时点结果看，"
            f"正价差倾向 {summary['positive_slots_count']} 个，负价差倾向 {summary['negative_slots_count']} 个，"
            f"中性/观望 {summary['neutral_slots_count']} 个，低可信或样本不足 {summary['low_confidence_slots_count']} 个。"
            f"高风险时段主要为：{top_risk}。建议重点关注：{recommended}；谨慎参与：{caution}；规避或观望：{observe}。"
        ),
        "timepoints": [
            {
                "timepoint": item.get("timepoint"),
                "prob_positive": item.get("prob_positive"),
                "prob_negative": item.get("prob_negative"),
                "risk_score": item.get("risk_score"),
                "risk_level": item.get("risk_level"),
                "reason_tags": item.get("reason_tags") or [],
                "direction_level": item.get("direction_level"),
                "recommendation": item.get("recommendation") or item.get("action_suggestion"),
                "confidence": item.get("confidence"),
                "sample_count": item.get("sample_count"),
                "rule_version": item.get("rule_version"),
            }
            for item in items
        ],
        "focus_summary": summary,
        "table": _risk_items_table(items),
        "evidence": [
            {
                "title": "24 时点方向概率",
                "summary": "依据正/负价差概率、方向等级、样本数和可信度划分重点关注、谨慎参与和观望时点。",
            }
        ],
    }


def _strategy(params: dict[str, Any]) -> dict[str, Any]:
    risk = _risk_query(params)
    items = risk.get("items") or []
    item = items[0] if items else {}
    return {
        **risk,
        "summary": item.get("explain_text") or "当前未形成明确可展示的方向判断。",
        "evidence": [
            {
                "title": f"{item.get('timepoint', params['timepoint'])} 方向概率",
                "summary": f"正价差概率 {item.get('prob_positive', '-')}, 负价差概率 {item.get('prob_negative', '-')}，建议：{item.get('action_suggestion', '-')}",
            }
        ]
        if item
        else [],
    }


def _backtest(params: dict[str, Any]) -> dict[str, Any]:
    end_date = params["date"]
    start_date = _date_days_ago(end_date, 30)
    result = profit_backtest_replay.run_profit_backtest(
        {
            "province": params["province"],
            "start_date": start_date,
            "end_date": end_date,
            "rule_version": "auto",
            "timepoint": params["timepoint"] or "all",
            "backtest_mode": "current_best_replay",
        }
    )
    return {"status": result.get("status") or "available", "backtest": result}


def _rule_selection(params: dict[str, Any]) -> dict[str, Any]:
    cached = harness_adapter.get_cached_harness_result(
        {
            "province": params["province"],
            "target_date": params["date"],
            "timepoint": params.get("timepoint") or "all",
            "backtest_window": "recent_14_days",
            "candidate_rules": ["A", "B", "C", "D", "E1", "E2", "E3"],
        }
    )
    if not cached or not cached.get("results") or cached.get("source") == "backend_fallback" or cached.get("is_demo_result"):
        return {
            "status": "insufficient_data",
            "summary": "当前候选规则对比数据不足，暂不能判断规则 A 是否最优。",
            "suggestion": "建议先在“自动探索”页面运行规则探索，再回来询问推荐规则和候选规则差异。",
            "evidence": [
                {
                    "title": "候选规则对比",
                    "summary": "尚未读取到可用于业务判断的真实候选规则对比结果。",
                }
            ],
        }

    results = cached.get("results") or []
    recommended_rule = cached.get("recommended_rule_id") or cached.get("recommended_rule") or ""
    recommended_reason = cached.get("recommended_reason") or cached.get("reason") or ""
    rows = []
    for item in results:
        rows.append(
            {
                "规则": item.get("rule_id") or item.get("rule_name") or "-",
                "业务解释": item.get("rule_name") or "-",
                "方向命中率": _percent(item.get("total_accuracy")),
                "强信号命中率": _percent(item.get("strong_signal_accuracy")),
                "样本覆盖": _percent(item.get("sample_coverage")),
                "样本数": item.get("sample_count") if item.get("sample_count") is not None else "-",
                "状态": item.get("recommend_status") or "-",
            }
        )
    return {
        "status": "available",
        "summary": (
            f"当前自动探索推荐规则为 {recommended_rule or '暂未明确'}。"
            f"{recommended_reason or '推荐原因需要结合候选规则对比继续复核。'}"
        ),
        "best_rule": recommended_rule,
        "recommended_reason": recommended_reason,
        "candidate_rules": results,
        "table": {
            "columns": ["规则", "业务解释", "方向命中率", "强信号命中率", "样本覆盖", "样本数", "状态"],
            "rows": rows,
        },
        "evidence": [
            {
                "title": "自动探索候选规则对比",
                "summary": "依据候选规则的方向命中、强信号表现、样本覆盖和样本不足情况进行比较。",
            }
        ],
    }


def _attribution(params: dict[str, Any]) -> dict[str, Any]:
    hypotheses = runtime_store.list_attribution_hypotheses(limit=10)
    if params.get("province"):
        hypotheses = [
            item
            for item in hypotheses
            if not item.get("affected_provinces") or params["province"] in item.get("affected_provinces", [])
        ]
    return {"status": "available" if hypotheses else "insufficient_data", "hypotheses": hypotheses[:5]}


def _evidence(params: dict[str, Any]) -> dict[str, Any]:
    start_date = _date_days_ago(params["date"], 30)
    market_events = market_event_store.list_market_events(
        {"province": params["province"], "start_date": start_date, "end_date": params["date"]}
    )
    evidence = evidence_store.evidence_context(
        {"province": params["province"], "start_date": start_date, "end_date": params["date"]}
    )
    return {
        "status": "available" if market_events or evidence.get("news") or evidence.get("rules") else "insufficient_data",
        "market_events": market_events[:8],
        "evidence": evidence,
    }


def _chart_analysis(question: str, params: dict[str, Any]) -> dict[str, Any]:
    factor_x = "风速"
    factor_y = "日前价格"
    for label in ["温度", "风速", "降水", "短波辐射", "短波", "竞价空间", "负荷", "新能源", "联络线", "日前价格", "实时价格"]:
        if label in question:
            if factor_x == "风速":
                factor_x = label
            elif label != factor_x:
                factor_y = label
                break
    end_date = params["date"]
    start_date = _date_days_ago(end_date, 14)
    return analysis_tools.correlation_analysis(
        province=params["province"],
        start_date=start_date,
        end_date=end_date,
        factor_x=factor_x,
        factor_y=factor_y,
        timepoint=None if params["timepoint"] == "all" else params["timepoint"],
    )


def _report_summary(params: dict[str, Any]) -> dict[str, Any]:
    risk = _risk_query({**params, "timepoint": "all"})
    items = risk.get("items") or []
    positive = [item for item in items if str(item.get("direction_level") or "").endswith("正向")]
    negative = [item for item in items if str(item.get("direction_level") or "").endswith("负向")]
    neutral = [item for item in items if item.get("direction_level") == "中性"]
    low = [item for item in items if item.get("confidence") == "低" or int(item.get("sample_count") or 0) < 20]
    return {
        **risk,
        "summary": (
            f"当日共 {len(items)} 个时点：正价差倾向 {len(positive)} 个，"
            f"负价差倾向 {len(negative)} 个，中性/观望 {len(neutral)} 个，低可信或样本不足 {len(low)} 个。"
        ),
        "focus_summary": _summarize_focus_slots(items),
        "table": _risk_items_table(items),
    }


def _report_generation(params: dict[str, Any], question: str) -> dict[str, Any]:
    report_kind = "风险报告"
    for label in ["日报", "周报", "月报", "回测报告", "策略分析报告", "极端风险预警报告", "管理层汇报", "PPT", "ppt"]:
        if label in question:
            report_kind = "汇报PPT" if label.lower() == "ppt" or label == "PPT" else label
            break
    summary = _report_summary({**params, "timepoint": "all"})
    return {
        **summary,
        "status": "available" if summary.get("items") else "partial",
        "report_kind": report_kind,
        "summary": (
            f"已按{report_kind}准备核心素材：包括 24 时点方向概况、重点关注时点和样本可信度。"
            "正式文件建议在“报告中心”生成，以便带入模板、图表和导出格式。"
        ),
        "evidence": [
            {
                "title": "报告素材",
                "summary": "报告内容应以风险结果、边界条件、市场事件和历史表现为依据，不由模型直接编造。",
            }
        ],
    }


def _unknown_business_context(question: str, params: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "partial",
        "summary": (
            "我先把这个问题按交易风控分析处理。当前问题没有明确落到单一工具，"
            "我会结合当前省份、日期、时点上下文，优先建议你查看风险方向、重点时点、边界条件、规则表现或历史回测。"
        ),
        "question": question,
        "context": {
            "province": params.get("province"),
            "date": params.get("date"),
            "timepoint": params.get("timepoint"),
        },
        "suggested_follow_ups": [
            "今天哪些时点风险最高？",
            "这个时点为什么正价差概率高？",
            "当前规则历史表现怎么样？",
            "边界条件对价差有什么影响？",
        ],
        "evidence": [
            {
                "title": "当前上下文",
                "summary": "已保留当前会话中的省份、日期、时点，用于后续追问补全。",
            }
        ],
    }


def run_tool(intent: str, question: str, params: dict[str, Any]) -> dict[str, Any]:
    if intent == "greeting":
        return _greeting(params)
    if intent in {"boundary", "factor_impact"}:
        return fengxiaoxian_boundary_tool.query_boundary_context(
            province=params["province"],
            date=params["date"],
            timepoint=params.get("timepoint") or "all",
            factor=params.get("factor") or "all_boundary",
        )
    if intent == "focus_slots":
        return _focus_slots(params)
    if intent == "recommendation":
        return _strategy(params) if params.get("timepoint") != "all" else _focus_slots(params)
    if intent == "data_query":
        return _data_query(question, params)
    if intent == "risk_query":
        return _risk_query(params)
    if intent == "strategy":
        return _strategy(params)
    if intent == "backtest":
        return _backtest(params)
    if intent == "rule_selection":
        return _rule_selection(params)
    if intent == "attribution":
        return _attribution(params)
    if intent == "evidence":
        return _evidence(params)
    if intent == "web_search":
        return _evidence(params)
    if intent == "chart_analysis":
        return _chart_analysis(question, params)
    if intent == "report_summary":
        return _report_summary(params)
    if intent == "report_generation":
        return _report_generation(params, question)
    return _unknown_business_context(question, params)
