from __future__ import annotations

from typing import Any


ANSWER_TYPE_MAP = {
    "greeting": "greeting",
    "boundary": "boundary",
    "factor_impact": "factor_impact",
    "focus_slots": "focus_slots",
    "recommendation": "recommendation",
    "data_query": "data_query",
    "risk_query": "risk_query",
    "strategy": "strategy",
    "rule_selection": "rule_selection",
    "backtest": "backtest",
    "attribution": "attribution",
    "evidence": "evidence",
    "chart_analysis": "chart_analysis",
    "report_summary": "report_summary",
    "report_generation": "report_summary",
    "web_search": "evidence",
    "unknown": "unknown",
}

TECH_WORDS = {
    "backend_fallback": "降级结果",
    "frontend_fallback": "降级结果",
    "fallback": "降级结果",
    "mock": "模拟结果",
    "cached": "缓存结果",
    "PredictionRecord": "历史预测记录",
    "ErrorCase": "偏差案例",
    "runtime_store": "本地记录",
    "API": "接口",
    "JSON": "结构化数据",
    "前端未参与计算。": "",
    "前端未参与计算": "",
}


def _clean(text: Any) -> str:
    out = str(text or "")
    for src, dst in TECH_WORDS.items():
        out = out.replace(src, dst)
    out = out.replace("，\n\n", "。\n\n").replace("，\n", "。\n")
    return out


def _percent(value: Any) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value) * 100:.0f}%"
    except (TypeError, ValueError):
        return str(value)


def _evidence_from_tool(tool_result: dict[str, Any]) -> list[dict[str, Any]]:
    evidence = tool_result.get("evidence")
    if isinstance(evidence, list):
        return [
            {
                "title": _clean(item.get("title") or item.get("source_title") or "依据"),
                "summary": _clean(item.get("summary") or item.get("content") or item.get("content_summary") or ""),
                "source": _clean(item.get("source_name") or ""),
                "url": item.get("source_url"),
            }
            for item in evidence[:5]
            if isinstance(item, dict)
        ]
    market_events = tool_result.get("market_events") or []
    if market_events:
        return [
            {
                "title": _clean(item.get("title") or "市场事件"),
                "summary": _clean(item.get("summary") or ""),
                "source": _clean(item.get("source_name") or ""),
                "url": item.get("source_url"),
            }
            for item in market_events[:5]
            if isinstance(item, dict)
        ]
    return []


def build_answer(intent: str, params: dict[str, Any], tool_result: dict[str, Any]) -> dict[str, Any]:
    answer = _clean(tool_result.get("summary") or "")
    warning = _clean(tool_result.get("warning") or "")
    confidence = "medium"
    related_slots: list[str] = []
    table = tool_result.get("table") if isinstance(tool_result.get("table"), dict) else None
    chart_result = tool_result.get("chart_result") if isinstance(tool_result.get("chart_result"), dict) else None

    if intent in {"boundary", "factor_impact"}:
        status = str(tool_result.get("status") or "")
        summary_map = tool_result.get("summary") if isinstance(tool_result.get("summary"), dict) else {}
        impact_map = tool_result.get("impact_explanation") if isinstance(tool_result.get("impact_explanation"), dict) else {}
        available = tool_result.get("available_factors") or []
        missing = tool_result.get("missing_factors") or []
        if status in {"success", "partial"} and summary_map:
            lines = []
            for factor, item in summary_map.items():
                if not isinstance(item, dict):
                    continue
                label = item.get("label") or factor
                if item.get("available"):
                    lines.append(
                        f"- {label}：已返回 {item.get('available_timepoint_count', 0)} 个可用时点，"
                        f"均值约 {item.get('avg_text', '-')}，最高出现在 {item.get('max_timepoint', '-')}，"
                        f"最低出现在 {item.get('min_timepoint', '-')}；{item.get('trend_text', '')}"
                    )
                else:
                    lines.append(f"- {label}：{item.get('missing_reason', '当前数据暂未返回。')}")
            available_text = "、".join(str(summary_map.get(name, {}).get("label") or name) for name in available) or "暂无"
            missing_text = "、".join(str(summary_map.get(name, {}).get("label") or name) for name in missing) or "无"
            impact_lines = [
                f"- {summary_map.get(name, {}).get('label') or name}：{text}"
                for name, text in impact_map.items()
                if name in summary_map
            ]
            completeness = (
                f"当前已接入的边界条件包括：{available_text}；暂未完整返回：{missing_text}。"
                if status == "partial"
                else f"当前所问边界条件已有数据返回：{available_text}。"
            )
            answer = (
                f"{params.get('province', '')} {params.get('date', '')} 的边界条件读取结果如下：\n"
                + "\n".join(lines)
                + "\n\n"
                + completeness
                + "\n\n对价差的可能影响：\n"
                + ("\n".join(impact_lines) if impact_lines else "当前仅能做机制层面的保守说明，仍需结合方向概率、样本和实时价格校验。")
                + "\n\n以上判断使用“可能”“倾向于”的风险解释口径，不能作为确定性交易结论。以上为风险辅助分析，不直接替代人工交易决策。"
            )
            confidence = "medium" if status == "success" else "low"
            table = tool_result.get("table") if isinstance(tool_result.get("table"), dict) else table
        elif status == "insufficient_data":
            answer = (
                "当前报告中暂未找到该日边界条件数据，因此无法判断边界条件对价差的影响。"
                "建议先确认竞价空间、负荷、新能源、联络线等数据是否已接入。"
            )
            confidence = "low"

    elif intent == "greeting":
        answer = (
            answer
            or "你好，我是风小险。你可以问我今天哪些时点需要重点关注、某个时点为什么偏正或偏负、边界条件怎么看、规则历史表现如何。"
        )
        confidence = "high"

    elif intent in {"focus_slots", "recommendation", "report_summary"}:
        focus = tool_result.get("focus_summary") or {}
        if focus:
            recommended = "、".join(focus.get("recommended_slots") or []) or "暂无"
            caution = "、".join(focus.get("caution_slots") or []) or "暂无"
            observe = "、".join((focus.get("avoid_or_observe_slots") or [])[:8]) or "暂无"
            answer = (
                f"从当前 {params.get('province', '')} {params.get('date', '')} 的 24 时点结果看，"
                f"正价差倾向 {focus.get('positive_slots_count', 0)} 个，"
                f"负价差倾向 {focus.get('negative_slots_count', 0)} 个，"
                f"中性/观望 {focus.get('neutral_slots_count', 0)} 个，"
                f"低可信或样本不足 {focus.get('low_confidence_slots_count', 0)} 个。\n\n"
                f"建议重点关注：{recommended}。\n"
                f"建议谨慎参与：{caution}。\n"
                f"建议规避或观望：{observe}。\n\n"
                "主要依据是这些时点的方向等级、正负价差概率、样本数和可信度。"
                "以上为风险辅助分析，不直接替代人工交易决策。"
            )
            confidence = "medium"
            table = tool_result.get("table") if isinstance(tool_result.get("table"), dict) else table
        elif not answer:
            answer = "当前没有足够的 24 时点结果，暂无法判断重点关注时点。"
            confidence = "low"
        elif intent == "recommendation" and "不直接替代人工交易决策" not in answer:
            answer = f"{answer}\n\n以上为风险辅助分析，不直接替代人工交易决策。"

    elif intent in {"risk_query", "strategy"}:
        items = tool_result.get("items") or []
        if items:
            first = items[0]
            related_slots = [str(item.get("timepoint")) for item in items[:8] if item.get("timepoint")]
            answer = (
                answer
                or f"{params['province']} {params['date']} {first.get('timepoint', params['timepoint'])}："
                f"正价差概率 {_percent(first.get('prob_positive'))}，负价差概率 {_percent(first.get('prob_negative'))}，"
                f"方向等级为{first.get('direction_level', '-')}，建议为{first.get('action_suggestion', '-')}。"
            )
            confidence = "high" if first.get("confidence") == "高" else "medium" if first.get("confidence") == "中" else "low"
        if intent == "strategy":
            answer = f"{answer}\n\n以上为风险辅助分析，不直接替代人工交易决策。"

    elif intent == "backtest":
        backtest = tool_result.get("backtest") or {}
        if backtest:
            answer = (
                f"{params['province']} 近段历史表现回看：交易次数 {backtest.get('trade_count', 0)}，"
                f"累计方向收益 {backtest.get('total_pnl', '-')}，单次平均收益 {backtest.get('avg_pnl_per_trade', '-')}，"
                f"最大亏损 {backtest.get('max_loss', '-')}。"
                "\n\n当前收益用于评估方向判断的历史表现，不代表最终交易结算结果。"
            )
            confidence = "medium" if backtest.get("status") in {"available", "partial"} else "low"

    elif intent == "rule_selection":
        if tool_result.get("status") == "insufficient_data":
            answer = (
                tool_result.get("summary")
                or "当前候选规则对比数据不足，暂不能判断规则 A 是否最优。"
            )
            suggestion = tool_result.get("suggestion")
            if suggestion:
                answer += f"\n\n下一步建议：{suggestion}"
            confidence = "low"
        else:
            best_rule = tool_result.get("best_rule") or "暂未明确"
            reason = tool_result.get("recommended_reason") or "推荐原因需要结合候选规则对比继续复核。"
            answer = (
                f"当前候选规则对比中，推荐规则为 {best_rule}。\n\n"
                f"主要依据：{reason}\n\n"
                "不建议只看规则名称判断优劣，应同时看方向命中、强信号表现、样本覆盖和样本不足情况。"
                "如果候选规则对比还未更新，建议先运行自动探索后再判断。"
            )
            confidence = "medium"
            table = tool_result.get("table") if isinstance(tool_result.get("table"), dict) else table

    elif intent == "attribution":
        hypotheses = tool_result.get("hypotheses") or []
        if hypotheses:
            lines = [
                f"{idx + 1}. {_clean(item.get('summary') or item.get('description') or '')}"
                for idx, item in enumerate(hypotheses[:5])
            ]
            answer = "当前待验证归因假设包括：\n" + "\n".join(lines)
        else:
            answer = "当前没有足够的偏差案例形成可展示的归因假设。"
            confidence = "low"

    elif intent in {"evidence", "web_search"}:
        events = tool_result.get("market_events") or []
        evidence = tool_result.get("evidence") or {}
        news = evidence.get("news") if isinstance(evidence, dict) else []
        rules = evidence.get("rules") if isinstance(evidence, dict) else []
        total = len(events) + len(news or []) + len(rules or [])
        answer = (
            f"近段时间共检索到 {total} 条相关市场信息。"
            if total
            else "当前没有检索到足够相关的市场事件或规则信息。"
        )
        confidence = "medium" if total else "low"

    elif intent == "chart_analysis":
        answer = _clean(tool_result.get("summary") or "当前数据不足，无法形成可靠图表分析。")
        if tool_result.get("correlation") is not None:
            answer += f" 相关系数约为 {tool_result.get('correlation')}，样本数 {tool_result.get('sample_count')}。"
        confidence = "medium" if tool_result.get("status") == "available" else "low"
        table = tool_result.get("table")
        chart_result = tool_result.get("chart_result")

    elif intent == "data_query":
        answer = answer or "已查询到对应数据。"
        confidence = "medium" if tool_result.get("status") == "available" else "low"

    if not answer:
        answer = (
            "我会先按交易风控问题处理：当前可用信息还不足以形成确定判断。"
            "你可以继续补充省份、日期、时点、想看的指标或报告类型，我会结合本轮上下文继续分析。"
        )
        confidence = "low"

    return {
        "answer": _clean(answer),
        "answer_type": ANSWER_TYPE_MAP.get(intent, "unknown"),
        "confidence": confidence,
        "related_slots": related_slots,
        "evidence": _evidence_from_tool(tool_result),
        "table": table,
        "chart_result": chart_result,
        "warning": warning or None,
    }
