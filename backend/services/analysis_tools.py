from __future__ import annotations

from datetime import datetime, timedelta
from math import sqrt
from typing import Any

from . import report_data_service

try:
    from risk_skills.risk_query_skill import actual_directions_for_date
except Exception:  # noqa: BLE001
    actual_directions_for_date = None  # type: ignore[assignment]


FACTOR_ALIASES = {
    "竞价空间": "bidding_space_mw",
    "负荷": "load_forecast_mw",
    "新能源": "new_energy_forecast_mw",
    "联络线": "interchange_forecast_mw",
    "风速": "weather_wind_speed",
    "降水": "precipitation",
    "短波": "shortwave_radiation",
    "短波辐射": "shortwave_radiation",
    "日前价格": "dayahead_price",
    "实时价格": "realtime_price",
    "价差": "actual_spread",
    "温度": "temperature_unavailable",
}


def _parse_date(value: str) -> datetime:
    return datetime.strptime(str(value).replace("/", "-")[:10], "%Y-%m-%d")


def _date_range(start_date: str, end_date: str) -> list[str]:
    start = _parse_date(start_date)
    end = _parse_date(end_date)
    days = []
    current = start
    while current <= end:
        days.append(current.strftime("%Y-%m-%d"))
        current += timedelta(days=1)
    return days


def _resolve_factor(text: str) -> str:
    for label, key in FACTOR_ALIASES.items():
        if label in str(text or ""):
            return key
    return str(text or "")


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    x_mean = sum(xs) / len(xs)
    y_mean = sum(ys) / len(ys)
    numerator = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys))
    x_den = sqrt(sum((x - x_mean) ** 2 for x in xs))
    y_den = sqrt(sum((y - y_mean) ** 2 for y in ys))
    if not x_den or not y_den:
        return None
    return round(numerator / (x_den * y_den), 4)


def _actual_for_day(province: str, target_date: str) -> dict[str, dict[str, Any]]:
    if actual_directions_for_date is None:
        return {}
    try:
        return actual_directions_for_date(target_date, province) or {}
    except Exception:
        return {}


def _collect_points(
    *,
    province: str,
    start_date: str,
    end_date: str,
    factor_x: str,
    factor_y: str,
    timepoint: str | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    warnings: list[str] = []
    rows: list[dict[str, Any]] = []
    x_key = _resolve_factor(factor_x)
    y_key = _resolve_factor(factor_y)
    if x_key == "temperature_unavailable" or y_key == "temperature_unavailable":
        return [], ["当前气象口径只接入风速、降水和短波辐射，暂未接入温度字段。"]

    for day in _date_range(start_date, end_date):
        try:
            context = report_data_service.load_report_context(
                {"province": province, "target_date": day, "timepoint": timepoint or "all"}
            )
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{day} 边界条件读取失败：{type(exc).__name__}")
            continue
        actuals = _actual_for_day(province, day)
        factors = context.get("selected_factors") or []
        for item in factors:
            tp = str(item.get("timepoint") or "")
            actual = actuals.get(tp) or {}
            merged = {
                **item,
                "dayahead_price": actual.get("dayahead_price"),
                "realtime_price": actual.get("realtime_price"),
                "actual_spread": actual.get("spread") or actual.get("actual_spread"),
            }
            x = merged.get(x_key)
            y = merged.get(y_key)
            if x is None or y is None:
                continue
            try:
                rows.append(
                    {
                        "date": day,
                        "timepoint": tp,
                        "factor_x": float(x),
                        "factor_y": float(y),
                    }
                )
            except (TypeError, ValueError):
                continue
    return rows, warnings


def correlation_analysis(
    *,
    province: str,
    start_date: str,
    end_date: str,
    factor_x: str,
    factor_y: str,
    timepoint: str | None = None,
) -> dict[str, Any]:
    rows, warnings = _collect_points(
        province=province,
        start_date=start_date,
        end_date=end_date,
        factor_x=factor_x,
        factor_y=factor_y,
        timepoint=timepoint,
    )
    if len(rows) < 3:
        return {
            "status": "insufficient_data",
            "summary": "当前数据不足，无法形成可靠相关性判断。",
            "sample_count": len(rows),
            "correlation": None,
            "table": {"columns": ["日期", "时点", "指标A", "指标B"], "rows": rows[:20]},
            "chart_result": None,
            "warnings": warnings,
        }
    corr = _pearson([row["factor_x"] for row in rows], [row["factor_y"] for row in rows])
    if corr is None:
        summary = "当前样本波动不足，无法形成可靠相关性判断。"
    elif abs(corr) >= 0.6:
        summary = f"样本显示两项指标存在较明显{'正' if corr > 0 else '负'}相关。"
    elif abs(corr) >= 0.3:
        summary = f"样本显示两项指标存在一定{'正' if corr > 0 else '负'}相关。"
    else:
        summary = "样本显示两项指标相关性较弱。"
    return {
        "status": "available",
        "summary": summary,
        "sample_count": len(rows),
        "correlation": corr,
        "table": {"columns": ["日期", "时点", "指标A", "指标B"], "rows": rows[:20]},
        "chart_result": {
            "type": "scatter",
            "title": f"{province} {factor_x} 与 {factor_y} 相关性",
            "points": rows[:120],
        },
        "warnings": warnings,
    }


def heatmap_analysis(**kwargs: Any) -> dict[str, Any]:
    result = correlation_analysis(**kwargs)
    if result.get("status") != "available":
        return {**result, "summary": "当前数据不足，无法生成可靠热力图。"}
    return {**result, "chart_result": {**(result.get("chart_result") or {}), "type": "heatmap"}}

