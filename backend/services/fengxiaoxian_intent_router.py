from __future__ import annotations

from typing import Any

from . import fengxiaoxian_entity_parser


INTENT_KEYWORDS: dict[str, list[str]] = {
    "greeting": ["你好", "您好", "hello", "hi", "在吗", "风小险"],
    "boundary": [
        "边界条件",
        "供需",
        "负荷",
        "新能源",
        "风电",
        "光伏",
        "竞价空间",
        "联络线",
        "外送",
        "受入",
        "水电",
        "非市场化",
        "气象",
        "温度",
        "天气",
    ],
    "factor_impact": [
        "对价差有什么影响",
        "影响价差",
        "影响价格",
        "影响正价差",
        "影响负价差",
        "支持正价差",
        "支持负价差",
        "会不会推高价差",
        "推高价差",
        "压低价差",
        "边界条件怎么看",
        "联络线怎么看",
        "竞价空间如何",
        "边界条件是否",
    ],
    "focus_slots": [
        "哪些时点值得重点关注",
        "哪些时点需要重点关注",
        "重点关注哪些时点",
        "今天哪些小时要看",
        "哪些小时风险大",
        "哪些时段风险高",
        "哪些时段风险最高",
        "风险最高",
        "高风险时段",
        "风险趋势",
        "最近14天风险",
        "最大风险时段",
        "重点时段",
        "风险时点",
        "值得关注",
        "需要关注",
        "重点看",
        "哪些点",
        "极端风险",
        "风险预测",
        "未来风险",
    ],
    "recommendation": [
        "推荐哪些时点",
        "哪些时点申报",
        "哪些小时适合申报",
        "怎么报",
        "怎么申报",
        "建议申报",
        "建议规避",
        "可以参与吗",
        "策略怎么做",
        "怎么推荐策略",
        "怎么推荐",
        "申报",
        "策略",
    ],
    "rule_selection": [
        "规则a",
        "规则 A",
        "规则A",
        "哪个规则",
        "哪条规则",
        "规则最优",
        "最好规则",
        "候选规则",
        "自动探索",
        "推荐规则",
        "规则表现",
        "规则对比",
        "应该用规则",
        "为什么选",
    ],
    "data_query": ["日前价格", "实时价格", "竞价空间", "负荷", "新能源", "联络线", "气象", "温度", "风速", "降水", "短波", "多少钱", "是多少"],
    "risk_query": ["正价差概率", "负价差概率", "风险", "风险分", "风险标签", "标签是什么意思", "方向", "这个时点怎么看", "怎么看"],
    "strategy": ["建议", "规避", "参与"],
    "backtest": ["回测", "收益", "最大亏损", "盈亏比", "交易次数", "胜率", "历史表现", "最大回撤", "sharpe", "Sharpe", "VaR", "CVaR"],
    "attribution": ["为什么错", "归因", "假设", "失效", "原因"],
    "evidence": ["新闻", "市场规则", "政策", "公告", "事件", "资讯", "检修", "电网事件"],
    "chart_analysis": ["相关性", "热力图", "趋势图", "画图", "趋势", "关系", "影响程度", "分析一下关系"],
    "report_summary": ["总结报告", "今天怎么看", "今日整体", "核心结论", "全日情况", "总结一下", "报告总结"],
    "report_generation": ["生成日报", "生成周报", "生成月报", "生成风险报告", "生成回测报告", "生成投资建议", "生成汇报PPT", "生成ppt", "生成PPT", "管理层汇报", "周报", "月报", "日报"],
    "web_search": ["联网搜索", "网上查", "搜索一下", "最新新闻", "最新政策", "市场公告", "天气预报"],
}


def normalize_date(value: Any) -> str:
    return fengxiaoxian_entity_parser.normalize_date(value)


def normalize_timepoint(value: Any) -> str:
    return fengxiaoxian_entity_parser.normalize_timepoint(value)


def enrich_params_from_question(payload: dict[str, Any]) -> dict[str, Any]:
    return fengxiaoxian_entity_parser.enrich_params_from_question(payload)


def detect_intent(question: str) -> dict[str, Any]:
    text = str(question or "")
    scores: dict[str, int] = {}
    matched: dict[str, list[str]] = {}
    for intent, keywords in INTENT_KEYWORDS.items():
        hits = [keyword for keyword in keywords if keyword in text]
        if hits:
            scores[intent] = len(hits)
            matched[intent] = hits

    if not scores:
        return {"intent": "unknown", "confidence": "low", "matched_keywords": []}
    if "greeting" in scores and len(text.strip()) <= 12:
        return {
            "intent": "greeting",
            "confidence": "high",
            "matched_keywords": matched.get("greeting", []),
        }
    if "chart_analysis" in scores and "风险趋势" not in text and "最近14天风险" not in text:
        return {
            "intent": "chart_analysis",
            "confidence": "high" if scores["chart_analysis"] >= 1 else "medium",
            "matched_keywords": matched.get("chart_analysis", []),
        }

    priority = [
        "greeting",
        "factor_impact",
        "boundary",
        "focus_slots",
        "recommendation",
        "rule_selection",
        "chart_analysis",
        "strategy",
        "backtest",
        "attribution",
        "evidence",
        "web_search",
        "data_query",
        "risk_query",
        "report_summary",
        "report_generation",
    ]
    best = sorted(scores, key=lambda key: (-scores[key], priority.index(key) if key in priority else 99))[0]
    confidence = "high" if scores[best] >= 2 else "medium"
    return {"intent": best, "confidence": confidence, "matched_keywords": matched.get(best, [])}
