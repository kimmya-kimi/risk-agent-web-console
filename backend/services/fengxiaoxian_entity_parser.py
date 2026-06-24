from __future__ import annotations

import re
from datetime import datetime
from typing import Any


PROVINCES = ["河北南网", "宁夏", "山东", "甘肃", "新疆"]

METRIC_KEYWORDS: dict[str, list[str]] = {
    "bidding_space_mw": ["日前竞价空间", "竞价空间"],
    "load_forecast_mw": ["全网负荷", "负荷"],
    "new_energy_forecast_mw": ["新能源"],
    "interchange_forecast_mw": ["联络线", "外送"],
    "dayahead_price": ["日前价格", "日前"],
    "realtime_price": ["实时价格", "实时"],
    "actual_spread": ["价差"],
    "weather_wind_speed": ["风速"],
    "precipitation": ["降水", "降雨"],
    "shortwave_radiation": ["短波辐射", "短波", "辐射"],
    "temperature": ["温度"],
}

BOUNDARY_FACTOR_KEYWORDS: dict[str, list[str]] = {
    "all_boundary": ["边界条件", "供需"],
    "load": ["负荷"],
    "renewable": ["新能源", "风电", "光伏"],
    "bidding_space": ["竞价空间"],
    "tie_line": ["联络线", "外送", "受入"],
    "weather": ["温度", "气象", "天气", "风速", "降水", "降雨", "短波辐射", "短波"],
}


def normalize_date(value: Any) -> str:
    text = str(value or "").strip().replace("/", "-")
    if not text:
        return datetime.now().strftime("%Y-%m-%d")
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text[:19], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text[:10]


def normalize_timepoint(value: Any) -> str:
    text = str(value or "all").strip()
    if text.lower() in {"all", "全日", "全天", ""}:
        return "all"
    match = re.search(r"(\d{1,2})(?::\d{1,2})?", text)
    if not match:
        return text
    hour = max(0, min(23, int(match.group(1))))
    return f"{hour:02d}:00"


def _extract_metric(question: str) -> tuple[str | None, str | None]:
    for key, labels in METRIC_KEYWORDS.items():
        for label in labels:
            if label in question:
                return key, label
    return None, None


def _extract_boundary_factor(question: str) -> str | None:
    for factor, labels in BOUNDARY_FACTOR_KEYWORDS.items():
        for label in labels:
            if label in question:
                return factor
    return None


def enrich_params_from_question(payload: dict[str, Any]) -> dict[str, Any]:
    question = str(payload.get("question") or "")
    params = dict(payload)

    # 明确提到省份时，以问题文本为准；否则沿用页面上下文。
    for province in PROVINCES:
        if province in question:
            params["province"] = province
            break
    params.setdefault("province", "宁夏")

    base_date = normalize_date(params.get("date") or params.get("target_date"))
    year = base_date[:4] if re.match(r"\d{4}-", base_date) else datetime.now().strftime("%Y")
    explicit_date = re.search(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", question)
    month_day = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*(?:日|号)?", question)
    if explicit_date:
        params["date"] = f"{int(explicit_date.group(1)):04d}-{int(explicit_date.group(2)):02d}-{int(explicit_date.group(3)):02d}"
    elif month_day:
        params["date"] = f"{year}-{int(month_day.group(1)):02d}-{int(month_day.group(2)):02d}"
    else:
        # “今天”使用前端传入 date；没有显式日期也使用页面上下文日期。
        params["date"] = base_date

    if re.search(r"全日|全天", question):
        params["timepoint"] = "all"
    else:
        time_match = re.search(r"(?:中午|上午|下午|晚上)?\s*(\d{1,2})\s*(?:点|时)(?!间)|(\d{1,2}):00", question)
        if time_match:
            hour = int(time_match.group(1) or time_match.group(2))
            params["timepoint"] = f"{max(0, min(23, hour)):02d}:00"
        else:
            params["timepoint"] = normalize_timepoint(params.get("timepoint"))

    metric, metric_label = _extract_metric(question)
    if metric:
        params["metric"] = metric
        params["metric_label"] = metric_label
    factor = _extract_boundary_factor(question)
    if factor:
        params["factor"] = factor
    params.setdefault("page_context", "dashboard")
    return params
