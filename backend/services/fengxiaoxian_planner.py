from __future__ import annotations

from typing import Any


INTENT_PLANS: dict[str, dict[str, Any]] = {
    "greeting": {
        "title": "能力引导",
        "tools": ["assistant_capability"],
        "steps": ["确认当前页面上下文", "说明可支持的风险、边界、规则、回测和报告问题"],
        "evidence_needed": ["当前页面上下文"],
    },
    "focus_slots": {
        "title": "重点时点识别",
        "tools": ["risk_query_24h", "risk_reason_tags"],
        "steps": ["读取 24 时点方向概率", "筛选高风险和高可信时点", "汇总正/负/中性分布", "给出重点关注、谨慎参与和观望时点"],
        "evidence_needed": ["正负价差概率", "方向等级", "样本数", "可信度", "原因标签"],
    },
    "recommendation": {
        "title": "交易风险建议",
        "tools": ["risk_query", "boundary_context", "backtest_summary"],
        "steps": ["识别目标时点或全日问题", "读取方向概率和样本诊断", "结合边界条件与历史表现", "形成风险辅助建议"],
        "evidence_needed": ["正负价差概率", "样本数", "可信度", "交易建议", "边界条件", "历史表现"],
    },
    "risk_query": {
        "title": "价差方向风险解释",
        "tools": ["risk_query", "diagnostics"],
        "steps": ["读取目标时点概率结果", "解释正负价差概率差异", "检查样本数和可信度", "输出风险来源和注意事项"],
        "evidence_needed": ["正价差概率", "负价差概率", "方向等级", "样本筛选诊断", "原因标签"],
    },
    "boundary": {
        "title": "边界条件分析",
        "tools": ["boundary_context"],
        "steps": ["读取竞价空间、负荷、新能源、联络线和气象数据", "识别缺失字段", "解释边界条件对价差方向的可能影响"],
        "evidence_needed": ["竞价空间", "负荷", "新能源", "联络线", "风速", "降水", "短波辐射"],
    },
    "factor_impact": {
        "title": "影响因子解释",
        "tools": ["boundary_context", "risk_query"],
        "steps": ["定位用户关心的因子", "读取该因子时序或当日水平", "结合价差方向概率做机制解释", "标注数据缺口"],
        "evidence_needed": ["目标因子数据", "方向概率", "样本支撑", "缺失字段"],
    },
    "data_query": {
        "title": "业务数据查询",
        "tools": ["data_query"],
        "steps": ["识别省份、日期、时点和指标", "读取对应业务数据", "返回可用窗口和缺失情况"],
        "evidence_needed": ["指标数值", "时点", "数据可用状态"],
    },
    "rule_selection": {
        "title": "规则比较",
        "tools": ["harness_result"],
        "steps": ["读取候选规则对比结果", "比较方向命中、强信号表现和样本覆盖", "说明当前推荐规则及风险"],
        "evidence_needed": ["候选规则", "方向命中率", "强信号表现", "样本覆盖", "样本不足"],
    },
    "strategy": {
        "title": "策略解释",
        "tools": ["risk_query", "harness_result", "backtest_summary"],
        "steps": ["读取当前规则下方向判断", "结合推荐规则和历史表现", "输出参与、谨慎或观望建议"],
        "evidence_needed": ["方向概率", "推荐规则", "收益回测摘要", "样本可信度"],
    },
    "backtest": {
        "title": "历史收益回看",
        "tools": ["profit_backtest"],
        "steps": ["确定回测窗口", "读取方向收益回测", "分析交易次数、累计方向收益、最大亏损和盈亏比", "说明口径限制"],
        "evidence_needed": ["交易次数", "累计方向收益", "单次平均收益", "最大亏损", "盈亏比"],
    },
    "attribution": {
        "title": "偏差归因实验",
        "tools": ["attribution_hypothesis", "error_cases"],
        "steps": ["读取偏差案例", "汇总归因假设", "说明假设状态", "提醒假设需经回测验证"],
        "evidence_needed": ["偏差案例", "归因假设", "验证状态"],
    },
    "evidence": {
        "title": "市场事件核验",
        "tools": ["market_events", "evidence_store"],
        "steps": ["读取市场事件和资讯", "筛选与省份和日期相关的信息", "解释可能影响的风险因子"],
        "evidence_needed": ["事件日期", "事件类型", "影响省份", "影响因子"],
    },
    "chart_analysis": {
        "title": "数据关系分析",
        "tools": ["analysis_tools"],
        "steps": ["识别两个分析因子", "读取历史样本", "计算相关性或趋势", "说明样本量和可信度"],
        "evidence_needed": ["样本数", "相关系数", "日期窗口"],
    },
    "report_summary": {
        "title": "报告总结",
        "tools": ["risk_query_24h", "boundary_context", "market_events"],
        "steps": ["读取全日 24 时点结果", "汇总风险方向", "提炼边界条件和市场事件", "生成业务化结论"],
        "evidence_needed": ["24 时点概率", "推荐时点", "边界条件", "市场事件"],
    },
    "report_generation": {
        "title": "报告生成规划",
        "tools": ["report_generator", "risk_query_24h", "backtest_summary"],
        "steps": ["识别报告类型", "准备风险、边界、回测和市场事件素材", "提示用户到报告中心生成正式文件"],
        "evidence_needed": ["报告类型", "日期范围", "风险摘要", "回测摘要"],
    },
    "web_search": {
        "title": "外部信息检索规划",
        "tools": ["market_events", "evidence_store"],
        "steps": ["识别需要外部核验的信息", "优先读取已沉淀市场事件", "说明当前系统是否已有来源"],
        "evidence_needed": ["新闻来源", "公告来源", "事件摘要"],
    },
}


def _default_plan(intent: str) -> dict[str, Any]:
    return {
        "title": "交易风控问题分析",
        "tools": ["risk_query", "data_query", "market_events"],
        "steps": ["结合当前会话上下文理解问题", "优先调用可用业务工具", "基于证据给出保守回答", "说明数据缺口和下一步可追问方向"],
        "evidence_needed": ["省份", "日期", "时点", "可用工具结果"],
        "intent": intent,
    }


def build_plan(
    *,
    question: str,
    intent: str,
    params: dict[str, Any],
    short_memory: dict[str, Any] | None = None,
    memory_used: bool = False,
) -> dict[str, Any]:
    base = dict(INTENT_PLANS.get(intent) or _default_plan(intent))
    tools = list(base.get("tools") or [])
    steps = list(base.get("steps") or [])
    evidence_needed = list(base.get("evidence_needed") or [])

    if memory_used:
        steps.insert(0, "结合最近会话补全省份、日期、时点或追问对象")
        if "short_term_memory" not in tools:
            tools.insert(0, "short_term_memory")
        evidence_needed.insert(0, "最近会话上下文")

    province = params.get("province") or "未指定"
    date = params.get("date") or params.get("target_date") or "未指定"
    timepoint = params.get("timepoint") or "未指定"
    plan = {
        "plan_id": f"fx-plan-{abs(hash((str(question), intent, province, date, timepoint))) % 10_000_000:07d}",
        "intent": intent,
        "title": base.get("title") or "交易风控问题分析",
        "objective": f"回答用户关于 {province} {date} {timepoint} 的交易风控问题",
        "tools": tools,
        "steps": steps,
        "evidence_needed": evidence_needed,
        "memory_used": bool(memory_used),
        "constraints": [
            "只基于工具返回结果和当前会话上下文组织回答",
            "不重新计算正负价差概率",
            "不直接修改规则或给出确定性交易指令",
        ],
    }
    return plan
