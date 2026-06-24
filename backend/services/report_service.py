from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from services import harness_adapter, report_data_service, risk_engine_adapter


pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))


def _pct(value: float | int | None) -> str:
    if value is None:
        return "-"
    return f"{float(value) * 100:.0f}%"


def _mw(value: float | int | None) -> str:
    if value is None:
        return "-"
    return f"{float(value):,.1f} MW"


def _num(value: float | int | None, suffix: str = "") -> str:
    if value is None:
        return "-"
    return f"{float(value):,.2f}{suffix}"


def _normal_rule(rule_version: str | None) -> str:
    if not rule_version or rule_version == "自动择优":
        return "auto"
    return rule_version


def _api_timepoint(timepoint: str | None) -> str:
    if not timepoint or timepoint == "全日":
        return "all"
    return timepoint


def _select_item(items: list[dict[str, Any]], selected_timepoint: str | None) -> dict[str, Any] | None:
    if selected_timepoint:
        item = next((candidate for candidate in items if candidate.get("timepoint") == selected_timepoint), None)
        if item:
            return item
    return items[0] if items else None


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    normal = ParagraphStyle(
        "RiskNormal",
        parent=base["Normal"],
        fontName="STSong-Light",
        fontSize=9.5,
        leading=15,
        textColor=colors.HexColor("#1f2937"),
    )
    return {
        "title": ParagraphStyle(
            "RiskTitle",
            parent=normal,
            fontName="STSong-Light",
            fontSize=20,
            leading=26,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#0f172a"),
            spaceAfter=8,
        ),
        "subtitle": ParagraphStyle(
            "RiskSubtitle",
            parent=normal,
            fontSize=10,
            leading=14,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#475569"),
            spaceAfter=12,
        ),
        "h2": ParagraphStyle(
            "RiskH2",
            parent=normal,
            fontSize=13,
            leading=18,
            textColor=colors.HexColor("#0f766e"),
            spaceBefore=10,
            spaceAfter=6,
        ),
        "normal": normal,
        "small": ParagraphStyle(
            "RiskSmall",
            parent=normal,
            fontSize=8.3,
            leading=12,
            textColor=colors.HexColor("#475569"),
        ),
        "table_header": ParagraphStyle(
            "RiskTableHeader",
            parent=normal,
            fontSize=8.8,
            leading=12,
            textColor=colors.white,
        ),
        "callout": ParagraphStyle(
            "RiskCallout",
            parent=normal,
            fontSize=10,
            leading=16,
            textColor=colors.HexColor("#0f172a"),
        ),
    }


def _paragraph(text: Any, style: ParagraphStyle) -> Paragraph:
    safe = str(text if text is not None else "-").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return Paragraph(safe, style)


def _simple_table(
    rows: list[list[Any]],
    widths: list[float],
    styles: dict[str, ParagraphStyle],
    *,
    repeat_header: bool = True,
) -> Table:
    wrapped = []
    for idx, row in enumerate(rows):
        style = styles["table_header"] if repeat_header and idx == 0 else styles["small"]
        wrapped.append([_paragraph(cell, style) for cell in row])
    table = Table(wrapped, colWidths=widths, repeatRows=1 if repeat_header else 0)
    table_styles = [
        ("FONTNAME", (0, 0), (-1, -1), "STSong-Light"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if repeat_header:
        table_styles.extend(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f8fafc")),
            ]
        )
    else:
        table_styles.append(("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")))
    table.setStyle(TableStyle(table_styles))
    return table


def _report_type(timepoint: str) -> str:
    return "全日版" if str(timepoint).lower() in {"all", "全日"} else "单时点版"


def _summary_rows(
    risk: dict[str, Any],
    selected: dict[str, Any] | None,
    harness: dict[str, Any] | None,
    report_type: str,
) -> list[list[Any]]:
    selected = selected or {}
    diagnostics = selected.get("diagnostics") or {}
    return [
        ["报告类型", report_type, "省份", risk.get("province", "-")],
        ["日期", risk.get("target_date", "-"), "关注时点", selected.get("timepoint", "全日")],
        ["时点", selected.get("timepoint", "全日"), "规则版本", risk.get("selected_rule_version") or risk.get("rule_version", "-")],
        ["正价差概率", _pct(selected.get("prob_positive")), "负价差概率", _pct(selected.get("prob_negative"))],
        ["方向等级", selected.get("direction_level", "-"), "交易建议", selected.get("action_suggestion", "-")],
        ["样本数", selected.get("sample_count", "-"), "可信度", selected.get("confidence", "-")],
    ]


def _availability_text(context: dict[str, Any]) -> str:
    availability = context.get("availability") or {}
    labels = {
        "supply": "供需/竞价空间",
        "ens_weather": "ENS气象",
        "wind_power": "风电预测",
        "photovoltaic_power": "光伏预测",
    }
    parts = []
    for key, label in labels.items():
        parts.append(f"{label}：{'已接入' if availability.get(key) == 'available' else '暂无数据'}")
    return "；".join(parts)


def _validate_data_quality(risk: dict[str, Any], context: dict[str, Any]) -> None:
    errors: list[str] = []
    for source_name, payload in [("风险结果", risk.get("data_quality") or {}), ("报告边界条件", context.get("data_quality") or {})]:
        if not isinstance(payload, dict):
            continue
        mismatches = payload.get("mismatches") or []
        if payload.get("status") == "error" or mismatches:
            errors.extend(f"{source_name}：{item}" for item in mismatches)
    if errors:
        raise ValueError("当前报告存在数据源不一致，已停止生成正式报告：" + "；".join(errors))


def _factor_sentence(factor: dict[str, Any]) -> str:
    return (
        f"供需情况：竞价空间 {_mw(factor.get('bidding_space_mw'))}，"
        f"新能源预测出力 {_mw(factor.get('new_energy_forecast_mw'))}，"
        f"光伏预测出力 {_mw(factor.get('photovoltaic_power_forecast_mw'))}，"
        f"风电预测出力 {_mw(factor.get('wind_power_forecast_mw'))}；"
        f"省内负荷 {_mw(factor.get('load_forecast_mw'))}，"
        f"省间外送 {_mw(factor.get('interchange_forecast_mw'))}。"
    )


def _weather_sentence(factor: dict[str, Any]) -> str:
    return (
        f"天气：风速 {_num(factor.get('weather_wind_speed'), ' m/s')}，"
        f"短波辐射 {_num(factor.get('shortwave_radiation'), ' W/m²')}，"
        f"降雨 {_num(factor.get('precipitation'), ' mm')}。"
    )


def _factor_rows(context: dict[str, Any], *, full_day: bool) -> list[list[Any]]:
    rows = [["时点", "竞价空间", "新能源", "光伏", "风电", "省内负荷", "省间外送", "ENS天气"]]
    if full_day:
        factors = [context["factors_by_timepoint"][tp] for tp in context["factors_by_timepoint"]]
    else:
        factors = context.get("selected_factors") or []
    for factor in factors:
        rows.append(
            [
                factor.get("timepoint", "-"),
                _mw(factor.get("bidding_space_mw")),
                _mw(factor.get("new_energy_forecast_mw")),
                _mw(factor.get("photovoltaic_power_forecast_mw")),
                _mw(factor.get("wind_power_forecast_mw")),
                _mw(factor.get("load_forecast_mw")),
                _mw(factor.get("interchange_forecast_mw")),
                (
                    f"风{_num(factor.get('weather_wind_speed'), 'm/s')} "
                    f"辐{_num(factor.get('shortwave_radiation'), 'W/m²')} "
                    f"雨{_num(factor.get('precipitation'), 'mm')}"
                ),
            ]
        )
    return rows


def _factor_summary_rows(context: dict[str, Any]) -> list[list[Any]]:
    summary = context.get("daily_summary") or {}
    return [
        ["指标", "日均", "最小", "最大"],
        ["竞价空间", _mw(summary.get("bidding_space_mw_avg")), _mw(summary.get("bidding_space_mw_min")), _mw(summary.get("bidding_space_mw_max"))],
        ["新能源预测", _mw(summary.get("new_energy_forecast_mw_avg")), _mw(summary.get("new_energy_forecast_mw_min")), _mw(summary.get("new_energy_forecast_mw_max"))],
        ["省内负荷", _mw(summary.get("load_forecast_mw_avg")), _mw(summary.get("load_forecast_mw_min")), _mw(summary.get("load_forecast_mw_max"))],
        ["省间外送", _mw(summary.get("interchange_forecast_mw_avg")), _mw(summary.get("interchange_forecast_mw_min")), _mw(summary.get("interchange_forecast_mw_max"))],
        ["风电预测", _mw(summary.get("wind_power_forecast_mw_avg")), _mw(summary.get("wind_power_forecast_mw_min")), _mw(summary.get("wind_power_forecast_mw_max"))],
        ["光伏预测", _mw(summary.get("photovoltaic_power_forecast_mw_avg")), _mw(summary.get("photovoltaic_power_forecast_mw_min")), _mw(summary.get("photovoltaic_power_forecast_mw_max"))],
        ["ENS风速", _num(summary.get("weather_wind_speed_avg"), " m/s"), _num(summary.get("weather_wind_speed_min"), " m/s"), _num(summary.get("weather_wind_speed_max"), " m/s")],
        ["ENS短波辐射", _num(summary.get("shortwave_radiation_avg"), " W/m²"), _num(summary.get("shortwave_radiation_min"), " W/m²"), _num(summary.get("shortwave_radiation_max"), " W/m²")],
        ["ENS降雨", _num(summary.get("precipitation_avg"), " mm"), _num(summary.get("precipitation_min"), " mm"), _num(summary.get("precipitation_max"), " mm")],
    ]


def _time_ranges(timepoints: list[str]) -> str:
    if not timepoints:
        return "无明显集中时段"
    hours = sorted({int(str(item).split(":")[0]) for item in timepoints if ":" in str(item)})
    if not hours:
        return "、".join(timepoints)
    ranges: list[str] = []
    start = prev = hours[0]
    for hour in hours[1:]:
        if hour == prev + 1:
            prev = hour
            continue
        ranges.append(f"{start:02d}:00" if start == prev else f"{start:02d}:00-{prev:02d}:00")
        start = prev = hour
    ranges.append(f"{start:02d}:00" if start == prev else f"{start:02d}:00-{prev:02d}:00")
    return "、".join(ranges)


def _short_time_list(timepoints: list[str], limit: int = 8) -> str:
    if not timepoints:
        return "暂无"
    shown = timepoints[:limit]
    suffix = "等" if len(timepoints) > limit else ""
    return "、".join(shown) + suffix


def _direction_overview(items: list[dict[str, Any]]) -> str:
    positive = [item.get("timepoint", "-") for item in items if "正向" in str(item.get("direction_level") or "")]
    negative = [item.get("timepoint", "-") for item in items if "负向" in str(item.get("direction_level") or "")]
    neutral = [item.get("timepoint", "-") for item in items if str(item.get("direction_level") or "") == "中性"]
    low_quality = [
        item.get("timepoint", "-")
        for item in items
        if str(item.get("confidence") or "") == "低" or int(item.get("sample_count") or 0) < 20
    ]
    return (
        f"当日 {len(items)} 个时点中，正价差倾向 {len(positive)} 个，主要集中在 {_time_ranges(positive)}；"
        f"负价差倾向 {len(negative)} 个，主要集中在 {_time_ranges(negative)}；"
        f"中性/观望时点 {len(neutral)} 个。"
        f"样本不足或低可信时点 {len(low_quality)} 个，涉及 {_short_time_list(low_quality)}。"
    )


def _recommendation_summary(items: list[dict[str, Any]]) -> str:
    focus: list[str] = []
    cautious: list[str] = []
    observe: list[str] = []
    for item in items:
        timepoint = str(item.get("timepoint") or "-")
        level = str(item.get("direction_level") or "")
        confidence = str(item.get("confidence") or "")
        sample_count = int(item.get("sample_count") or 0)
        suggestion = str(item.get("action_suggestion") or "")
        if "正向" in level and confidence != "低" and sample_count >= 20:
            focus.append(timepoint)
        elif "正向" in level:
            cautious.append(timepoint)
        elif "负向" in level or "规避" in suggestion or "保守" in suggestion:
            observe.append(timepoint)
        else:
            cautious.append(timepoint)
    return (
        f"建议重点关注/可参与时点：{_short_time_list(focus)}；"
        f"建议谨慎参与时点：{_short_time_list(cautious)}；"
        f"负价差概率较高或建议规避/观望时点：{_short_time_list(observe)}。"
        "以上为风险提示型建议，不代表必须交易。"
    )


def _range_text(summary: dict[str, Any], field: str, unit: str = " MW") -> str | None:
    avg = summary.get(f"{field}_avg")
    min_value = summary.get(f"{field}_min")
    max_value = summary.get(f"{field}_max")
    if avg is None and min_value is None and max_value is None:
        return None
    if unit == " MW":
        return f"日均 {_mw(avg)}，区间 {_mw(min_value)} 至 {_mw(max_value)}"
    return f"日均 {_num(avg, unit)}，区间 {_num(min_value, unit)} 至 {_num(max_value, unit)}"


def _boundary_summary(context: dict[str, Any]) -> str:
    summary = context.get("daily_summary") or {}
    parts = []
    for label, field in [
        ("竞价空间", "bidding_space_mw"),
        ("负荷", "load_forecast_mw"),
        ("新能源", "new_energy_forecast_mw"),
        ("联络线", "interchange_forecast_mw"),
    ]:
        text = _range_text(summary, field)
        if text:
            parts.append(f"{label}{text}")
    if not parts:
        return "当前报告未提供完整边界条件数值，建议结合竞价空间、负荷、新能源及联络线变化继续复核。"
    missing = [
        label
        for label, field in [
            ("竞价空间", "bidding_space_mw"),
            ("负荷", "load_forecast_mw"),
            ("新能源", "new_energy_forecast_mw"),
            ("联络线", "interchange_forecast_mw"),
        ]
        if _range_text(summary, field) is None
    ]
    suffix = f"；其中{ '、'.join(missing) }暂未完整展示，建议继续复核。" if missing else "。"
    return "从边界条件看，" + "；".join(parts) + suffix


def _core_conclusion(items: list[dict[str, Any]], context: dict[str, Any]) -> list[str]:
    if not items:
        return ["当前未返回有效方向概率结果，建议先完成价差风险评估后再生成风险报告。"]
    return [
        _direction_overview(items),
        _recommendation_summary(items),
        _boundary_summary(context),
    ]


def _risk_rows(items: list[dict[str, Any]]) -> list[list[Any]]:
    rows = [["时点", "正价差概率", "负价差概率", "方向等级", "样本数", "可信度", "建议"]]
    for item in items:
        rows.append(
            [
                item.get("timepoint", "-"),
                _pct(item.get("prob_positive")),
                _pct(item.get("prob_negative")),
                item.get("direction_level", "-"),
                item.get("sample_count", "-"),
                item.get("confidence", "-"),
                item.get("action_suggestion", "-"),
            ]
        )
    return rows


def _harness_rows(harness: dict[str, Any] | None) -> list[list[Any]]:
    rows = [["规则", "总命中率", "强信号命中率", "覆盖率", "样本不足率", "校准", "得分", "状态"]]
    if not harness:
        rows.append(["-", "-", "-", "-", "-", "暂无规则探索结果", "-", "请先运行自动探索"])
        return rows
    for item in harness.get("results", []):
        rows.append(
            [
                item.get("rule_id", "-"),
                _pct(item.get("total_accuracy")),
                _pct(item.get("strong_signal_accuracy")),
                _pct(item.get("sample_coverage")),
                _pct(item.get("insufficient_sample_rate")),
                item.get("calibration_status", "-"),
                item.get("score", "-"),
                item.get("recommend_status", "-"),
            ]
        )
    return rows


def _diagnostics_rows(selected: dict[str, Any] | None) -> list[list[Any]]:
    diagnostics = (selected or {}).get("diagnostics") or {}
    if diagnostics.get("ens_weather_filter_applied"):
        return [
            ["筛选步骤", "剩余样本数"],
            ["初始样本", diagnostics.get("initial_samples", 0)],
            ["日期范围筛选", diagnostics.get("date_range_filtered_samples", 0)],
            ["节假日筛选", diagnostics.get("holiday_filtered_samples", 0)],
            ["同小时筛选", diagnostics.get("same_hour_samples", 0)],
            ["ENS气象筛选", diagnostics.get("ens_weather_filtered_samples", 0)],
            ["最终有效样本", diagnostics.get("final_samples", 0)],
        ]
    return [
        ["筛选步骤", "剩余样本数"],
        ["初始样本", diagnostics.get("initial_samples", 0)],
        ["日期范围筛选", diagnostics.get("date_range_filtered_samples", 0)],
        ["节假日筛选", diagnostics.get("holiday_filtered_samples", 0)],
        ["同小时筛选", diagnostics.get("same_hour_samples", 0)],
        ["竞价空间筛选", diagnostics.get("bidding_space_filtered_samples", 0)],
        ["新能源筛选", diagnostics.get("renewable_filtered_samples", 0)],
        ["最终有效样本", diagnostics.get("final_samples", 0)],
    ]


def _footer(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("STSong-Light", 8)
    canvas.setFillColor(colors.HexColor("#64748b"))
    canvas.drawString(18 * mm, 12 * mm, "交易风控台")
    canvas.drawRightString(A4[0] - 18 * mm, 12 * mm, f"第 {doc.page} 页")
    canvas.restoreState()


def generate_pdf_report(params: dict[str, Any]) -> tuple[bytes, str]:
    risk_params = {
        "province": params.get("province") or "宁夏",
        "target_date": params.get("target_date"),
        "timepoint": _api_timepoint(params.get("timepoint")),
        "rule_version": _normal_rule(params.get("rule_version")),
    }
    risk = risk_engine_adapter.query_risk_real(risk_params)
    items = risk.get("items", [])
    selected = _select_item(items, params.get("selected_timepoint"))
    report_context = report_data_service.load_report_context(
        {
            "province": risk_params["province"],
            "target_date": risk_params["target_date"],
            "timepoint": risk_params["timepoint"],
            "selected_timepoint": selected.get("timepoint") if selected else params.get("selected_timepoint"),
        }
    )
    _validate_data_quality(risk, report_context)
    selected_factor = (report_context.get("selected_factors") or [{}])[0]
    report_type = _report_type(risk_params["timepoint"])
    full_day = report_type == "全日版"
    harness = harness_adapter.get_cached_harness_result(
        {
            "province": risk_params["province"],
            "target_date": risk_params["target_date"],
            "timepoint": risk_params["timepoint"],
            "backtest_window": params.get("backtest_window") or "recent_14_days",
            "candidate_rules": params.get("candidate_rules") or ["A", "B", "C", "D", "E1", "E2", "E3"],
        }
    )

    styles = _styles()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title="交易风控台风险报告",
    )
    story: list[Any] = []
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    story.append(_paragraph(f"交易风控台风险报告（{report_type}）", styles["title"]))
    story.append(
        _paragraph(
            f"电力交易风险量化与智能决策控制台 · 生成时间：{generated_at}",
            styles["subtitle"],
        )
    )
    story.append(_simple_table(_summary_rows(risk, selected, harness, report_type), [24 * mm, 58 * mm, 28 * mm, 58 * mm], styles, repeat_header=False))
    story.append(Spacer(1, 8))
    story.append(
        _simple_table(
            [
                ["报告说明", "本报告展示正负价差方向概率、样本诊断、规则探索与边界条件概况，用于交易方向风险决策参考。"],
                ["数据接入", _availability_text(report_context)],
            ],
            [28 * mm, 140 * mm],
            styles,
            repeat_header=False,
        )
    )

    story.append(_paragraph("一、核心结论", styles["h2"]))
    for conclusion in _core_conclusion(items, report_context):
        story.append(_paragraph(conclusion, styles["callout"]))
        story.append(Spacer(1, 4))
    if selected:
        story.append(_paragraph(selected.get("explain_text", "当前无解释文本。"), styles["callout"]))
    if harness:
        story.append(_paragraph(harness.get("recommended_reason") or harness.get("reason") or "规则探索已完成，建议结合方向概率与样本可信度综合判断。", styles["callout"]))

    story.append(_paragraph("二、方向概率结果", styles["h2"]))
    story.append(_simple_table(_risk_rows(items), [18 * mm, 24 * mm, 24 * mm, 24 * mm, 18 * mm, 18 * mm, 30 * mm], styles))

    story.append(_paragraph("三、供需与天气因子", styles["h2"]))
    if full_day:
        story.append(_simple_table(_factor_summary_rows(report_context), [42 * mm, 38 * mm, 38 * mm, 38 * mm], styles))
        story.append(Spacer(1, 6))
    story.append(_simple_table(_factor_rows(report_context, full_day=full_day), [16 * mm, 22 * mm, 21 * mm, 20 * mm, 20 * mm, 22 * mm, 22 * mm, 28 * mm], styles))

    story.append(PageBreak())
    story.append(_paragraph("四、样本筛选诊断", styles["h2"]))
    story.append(_simple_table(_diagnostics_rows(selected), [60 * mm, 45 * mm], styles))
    diagnostics = (selected or {}).get("diagnostics") or {}
    story.append(Spacer(1, 8))
    story.append(
        _paragraph(
            f"筛掉最多步骤：{diagnostics.get('dropped_most_step') or '-'}；"
            f"是否触发放宽条件：{'是' if diagnostics.get('fallback_triggered') else '否'}；"
            f"说明：{diagnostics.get('sample_quality_comment') or '-'}",
            styles["normal"],
        )
    )

    story.append(_paragraph("五、规则探索对比", styles["h2"]))
    story.append(_simple_table(_harness_rows(harness), [16 * mm, 22 * mm, 26 * mm, 21 * mm, 24 * mm, 25 * mm, 16 * mm, 18 * mm], styles))

    story.append(_paragraph("六、图表日期说明", styles["h2"]))
    story.append(
        _simple_table(
            [
                ["日期", risk_params["target_date"]],
            ],
            [28 * mm, 140 * mm],
            styles,
            repeat_header=False,
        )
    )

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    filename = f"risk-report-{risk_params['province']}-{risk_params['target_date']}-{risk_params['timepoint']}-{report_type}.pdf"
    return buffer.getvalue(), filename
