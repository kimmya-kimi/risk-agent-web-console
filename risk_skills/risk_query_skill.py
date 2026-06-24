from __future__ import annotations

from typing import Any

from . import province_router
from .province_adapters import ningxia_adapter


# 当前 Harness 仍以统一候选规则集运行；后续新增省份时可改为按 province 取规则。
RULES = ningxia_adapter.RULES
RiskSkillError = ningxia_adapter.RiskSkillError
RealEmptyError = ningxia_adapter.RealEmptyError

normalize_date = ningxia_adapter.normalize_date
normalize_hour = ningxia_adapter.normalize_hour
display_timepoint = ningxia_adapter.display_timepoint
all_day_hours = ningxia_adapter.all_day_hours
get_engine = ningxia_adapter.get_engine


def check_available(province: Any = "宁夏") -> bool:
    return province_router.check_available(province)


def get_last_logs(province: Any = "宁夏") -> list[dict[str, str]]:
    return province_router.get_last_logs(province)


def get_last_error(province: Any = "宁夏") -> str:
    return province_router.get_last_error(province)


def supported_provinces() -> list[str]:
    return province_router.supported_provinces()


def _is_auto_rule(rule_version: Any) -> bool:
    return str(rule_version or "").strip().startswith("AUTO_")


def query_risk(params: dict[str, Any]) -> dict[str, Any]:
    if _is_auto_rule(params.get("rule_version")):
        from .harness_skill import query_auto_rule_risk

        return query_auto_rule_risk(params)
    return province_router.query_risk(params)


def diagnose_risk(params: dict[str, Any]) -> dict[str, Any]:
    if _is_auto_rule(params.get("rule_version")):
        result = query_risk(params)
        item = result["items"][0] if result.get("items") else {}
        return {
            "province": result.get("province") or params.get("province") or "宁夏",
            "target_date": result.get("target_date") or params.get("target_date"),
            "timepoint": item.get("timepoint") or params.get("timepoint") or "",
            "source": result.get("source") or "real",
            "diagnostics": item.get("diagnostics") or {},
            "logs": result.get("logs", []),
        }
    return province_router.diagnose_risk(params)


def actual_direction(params: dict[str, Any]) -> dict[str, Any]:
    return province_router.actual_direction(params)


def actual_directions_for_date(target_date: str, province: Any = "宁夏") -> dict[str, dict[str, Any]]:
    return province_router.actual_directions_for_date(target_date, province)
