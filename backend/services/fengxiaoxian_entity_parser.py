from __future__ import annotations

import re
from datetime import date, datetime, timedelta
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


def _parse_date_obj(value: Any) -> date | None:
    text = str(value or "").strip().replace("/", "-")
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text[:19], fmt).date()
        except ValueError:
            continue
    return None


def normalize_date(value: Any) -> str:
    parsed = _parse_date_obj(value)
    if parsed is not None:
        return parsed.strftime("%Y-%m-%d")
    text = str(value or "").strip().replace("/", "-")
    if not text:
        return datetime.now().strftime("%Y-%m-%d")
    return text[:10]


def has_explicit_province(question: str) -> bool:
    return any(province in str(question or "") for province in PROVINCES)


def has_explicit_date(question: str) -> bool:
    text = str(question or "")
    return bool(
        re.search(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", text)
        or re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*(?:日|号)?", text)
        or re.search(r"(?<!\d)(\d{1,2})\s*(?:日|号)(?!\d)", text)
        or re.search(r"今天|明天|昨天|前天", text)
    )


def has_explicit_timepoint(question: str) -> bool:
    text = str(question or "")
    return bool(re.search(r"全日|全天", text) or re.search(r"(?:中午|上午|下午|晚上)?\s*(\d{1,2})\s*(?:点|时)(?!间)|(\d{1,2}):00", text))


def resolve_date_from_question(question: str, base_date: Any) -> str:
    """Resolve Chinese date references against the current page/conversation date."""
    text = str(question or "")
    base = _parse_date_obj(base_date) or _parse_date_obj(normalize_date(base_date)) or datetime.now().date()

    explicit_date = re.search(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", text)
    if explicit_date:
        try:
            return date(
                int(explicit_date.group(1)),
                int(explicit_date.group(2)),
                int(explicit_date.group(3)),
            ).strftime("%Y-%m-%d")
        except ValueError:
            return base.strftime("%Y-%m-%d")

    month_day = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*(?:日|号)?", text)
    if month_day:
        try:
            return date(base.year, int(month_day.group(1)), int(month_day.group(2))).strftime("%Y-%m-%d")
        except ValueError:
            return base.strftime("%Y-%m-%d")

    if "前天" in text:
        return (base - timedelta(days=2)).strftime("%Y-%m-%d")
    if "昨天" in text:
        return (base - timedelta(days=1)).strftime("%Y-%m-%d")
    if "明天" in text:
        return (base + timedelta(days=1)).strftime("%Y-%m-%d")
    if "今天" in text:
        return base.strftime("%Y-%m-%d")

    day_only = re.search(r"(?<!\d)(\d{1,2})\s*(?:日|号)(?!\d)", text)
    if day_only:
        try:
            return date(base.year, base.month, int(day_only.group(1))).strftime("%Y-%m-%d")
        except ValueError:
            return base.strftime("%Y-%m-%d")

    return base.strftime("%Y-%m-%d")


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
    params["date"] = resolve_date_from_question(question, base_date)
    params["_explicit_date_in_question"] = has_explicit_date(question)
    params["_explicit_province_in_question"] = has_explicit_province(question)
    params["_explicit_timepoint_in_question"] = has_explicit_timepoint(question)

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
