from __future__ import annotations

from typing import Any

from . import report_data_service


FACTOR_DEFS: dict[str, dict[str, Any]] = {
    "bidding_space": {
        "label": "竞价空间",
        "keys": ["bidding_space_mw"],
        "unit": "MW",
        "impact": "竞价空间偏宽通常意味着供需相对宽松，可能压低价格中枢；竞价空间收窄时，价格上行或价差波动风险可能增加。",
    },
    "load": {
        "label": "负荷",
        "keys": ["load_forecast_mw"],
        "unit": "MW",
        "impact": "负荷走高通常会抬升需求侧压力，若新能源或外来电不能同步增加，可能推高价格。",
    },
    "renewable": {
        "label": "新能源",
        "keys": ["new_energy_forecast_mw", "wind_power_forecast_mw", "photovoltaic_power_forecast_mw"],
        "unit": "MW",
        "impact": "新能源出力增加通常会压低价格，尤其在低负荷时段可能增强低价或负价差风险。",
    },
    "tie_line": {
        "label": "联络线",
        "keys": ["interchange_forecast_mw"],
        "unit": "MW",
        "impact": "联络线受入或外送变化会改变省内供需平衡，可能影响局部时段价格方向。",
    },
    "weather": {
        "label": "气象",
        "keys": ["weather_wind_speed", "shortwave_radiation", "precipitation"],
        "unit": "",
        "impact": "气象主要通过风电、光伏和负荷预期间接影响价差，需结合新能源预测和负荷变化共同判断。",
    },
}

ALL_FACTORS = ["bidding_space", "load", "renewable", "tie_line", "weather"]


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return None


def _value_for_factor(row: dict[str, Any], factor: str) -> float | None:
    keys = FACTOR_DEFS[factor]["keys"]
    values = [_float_or_none(row.get(key)) for key in keys]
    numeric = [value for value in values if value is not None]
    if not numeric:
        return None
    if factor == "renewable":
        return values[0] if values[0] is not None else round(sum(numeric), 3)
    if factor == "weather":
        return numeric[0]
    if len(numeric) > 1:
        return round(sum(numeric), 3)
    return numeric[0]


def _format_value(value: Any, unit: str) -> str:
    number = _float_or_none(value)
    if number is None:
        return "-"
    return f"{number:,.2f}{(' ' + unit) if unit else ''}"


def _series_for_factor(rows: list[dict[str, Any]], factor: str) -> list[dict[str, Any]]:
    output = []
    for row in rows:
        value = _value_for_factor(row, factor)
        if value is not None:
            output.append({"timepoint": row.get("timepoint"), "value": value})
    return output


def _trend_text(factor: str, series: list[dict[str, Any]]) -> str:
    label = FACTOR_DEFS[factor]["label"]
    if not series:
        return f"{label}数据暂未返回。"
    values = [float(item["value"]) for item in series]
    first_half = values[: max(1, len(values) // 2)]
    second_half = values[max(1, len(values) // 2) :]
    if not second_half:
        return f"{label}当前仅有单时点数据。"
    early_avg = sum(first_half) / len(first_half)
    late_avg = sum(second_half) / len(second_half)
    if late_avg > early_avg * 1.08:
        return f"{label}后半日相对前半日偏高。"
    if late_avg < early_avg * 0.92:
        return f"{label}后半日相对前半日回落。"
    return f"{label}日内整体相对平稳。"


def _factor_summary(factor: str, series: list[dict[str, Any]]) -> dict[str, Any]:
    definition = FACTOR_DEFS[factor]
    if not series:
        return {
            "available": False,
            "label": definition["label"],
            "missing_reason": f"当前省份该日{definition['label']}数据未接入或未返回。",
        }
    values = [float(item["value"]) for item in series]
    max_item = max(series, key=lambda item: float(item["value"]))
    min_item = min(series, key=lambda item: float(item["value"]))
    avg = round(sum(values) / len(values), 3)
    return {
        "available": True,
        "label": definition["label"],
        "available_timepoint_count": len(series),
        "avg": avg,
        "avg_text": _format_value(avg, definition["unit"]),
        "max_timepoint": max_item.get("timepoint"),
        "max_value": max_item.get("value"),
        "max_text": _format_value(max_item.get("value"), definition["unit"]),
        "min_timepoint": min_item.get("timepoint"),
        "min_value": min_item.get("value"),
        "min_text": _format_value(min_item.get("value"), definition["unit"]),
        "trend_text": _trend_text(factor, series),
    }


def query_boundary_context(
    province: str,
    date: str,
    timepoint: str = "all",
    factor: str = "all_boundary",
) -> dict[str, Any]:
    requested = ALL_FACTORS if factor in {"", "all_boundary", None} else [factor]
    requested = [item for item in requested if item in FACTOR_DEFS] or ALL_FACTORS
    try:
        context = report_data_service.load_report_context(
            {"province": province, "target_date": date, "timepoint": timepoint}
        )
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "insufficient_data",
            "province": province,
            "date": date,
            "timepoint": timepoint,
            "factor": factor,
            "available_factors": [],
            "missing_factors": requested,
            "series": {},
            "summary": {},
            "impact_explanation": {name: FACTOR_DEFS[name]["impact"] for name in requested},
            "evidence": [],
            "warning": f"{type(exc).__name__}: {exc}",
        }

    rows = context.get("selected_factors") or []
    series = {name: _series_for_factor(rows, name) for name in requested}
    summary = {name: _factor_summary(name, series[name]) for name in requested}
    available_factors = [name for name, item in summary.items() if item.get("available")]
    missing_factors = [name for name in requested if name not in available_factors]
    if not available_factors:
        status = "insufficient_data"
    elif missing_factors:
        status = "partial"
    else:
        status = "success"

    evidence = []
    for name in available_factors:
        item = summary[name]
        evidence.append(
            {
                "type": "boundary_condition",
                "title": item["label"],
                "content": (
                    f"已返回 {item.get('available_timepoint_count', 0)} 个可用时点，"
                    f"均值约 {item.get('avg_text', '-')}，最高 {item.get('max_timepoint', '-')}，"
                    f"最低 {item.get('min_timepoint', '-')}。"
                ),
            }
        )
    label_summary = "、".join(FACTOR_DEFS[name]["label"] for name in available_factors) or "暂无"
    missing_summary = "、".join(FACTOR_DEFS[name]["label"] for name in missing_factors) or "无"
    return {
        "status": status,
        "province": province,
        "date": date,
        "timepoint": timepoint,
        "factor": factor or "all_boundary",
        "available_factors": available_factors,
        "missing_factors": missing_factors,
        "series": series,
        "summary": summary,
        "impact_explanation": {name: FACTOR_DEFS[name]["impact"] for name in requested},
        "evidence": evidence,
        "table": {
            "columns": ["因子", "可用时点数", "均值", "最高时点", "最高值", "最低时点", "最低值", "趋势"],
            "rows": [
                {
                    "因子": item.get("label"),
                    "可用时点数": item.get("available_timepoint_count") if item.get("available") else 0,
                    "均值": item.get("avg_text") if item.get("available") else "-",
                    "最高时点": item.get("max_timepoint") if item.get("available") else "-",
                    "最高值": item.get("max_text") if item.get("available") else "-",
                    "最低时点": item.get("min_timepoint") if item.get("available") else "-",
                    "最低值": item.get("min_text") if item.get("available") else "-",
                    "趋势": item.get("trend_text") if item.get("available") else item.get("missing_reason"),
                }
                for item in summary.values()
            ],
        },
        "business_summary": f"当前已接入边界因子：{label_summary}；暂未完整返回：{missing_summary}。",
    }
