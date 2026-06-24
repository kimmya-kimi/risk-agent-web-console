from __future__ import annotations

from types import ModuleType
from typing import Any

from .province_adapters import gansu_adapter, hebei_south_adapter, ningxia_adapter, shandong_adapter, xinjiang_adapter


PROVINCE_ALIASES = {
    "宁夏": "ningxia",
    "nx": "ningxia",
    "ningxia": "ningxia",
    "山东": "shandong",
    "山东省": "shandong",
    "sd": "shandong",
    "shandong": "shandong",
    "甘肃": "gansu",
    "甘肃省": "gansu",
    "gs": "gansu",
    "gansu": "gansu",
    "河北南网": "hebei_south",
    "河北": "hebei_south",
    "河北省": "hebei_south",
    "冀南": "hebei_south",
    "hebei": "hebei_south",
    "hebei_nw": "hebei_south",
    "hbnw": "hebei_south",
    "新疆": "xinjiang",
    "新疆维吾尔自治区": "xinjiang",
    "xj": "xinjiang",
    "xinjiang": "xinjiang",
}

ADAPTERS: dict[str, ModuleType] = {
    "ningxia": ningxia_adapter,
    "shandong": shandong_adapter,
    "gansu": gansu_adapter,
    "hebei_south": hebei_south_adapter,
    "xinjiang": xinjiang_adapter,
}


class UnsupportedProvinceError(RuntimeError):
    pass


def normalize_province(value: Any) -> str:
    text = str(value or "宁夏").strip()
    return PROVINCE_ALIASES.get(text, text)


def supported_provinces() -> list[str]:
    return ["宁夏", "山东", "甘肃", "河北南网", "新疆"]


def get_adapter(province: Any = "宁夏") -> ModuleType:
    key = normalize_province(province)
    adapter = ADAPTERS.get(key)
    if adapter is None:
        raise UnsupportedProvinceError(
            f"当前真实 Risk Skill 已完成宁夏、山东、甘肃、河北南网、新疆 adapter，{province or '-'} 尚未接入独立省份数据适配"
        )
    return adapter


def get_rules(province: Any = "宁夏") -> dict[str, dict[str, Any]]:
    return get_adapter(province).RULES


def check_available(province: Any = "宁夏") -> bool:
    try:
        return bool(get_adapter(province).check_available())
    except Exception:
        return False


def query_risk(params: dict[str, Any]) -> dict[str, Any]:
    adapter = get_adapter(params.get("province") or "宁夏")
    return adapter.query_risk(params)


def diagnose_risk(params: dict[str, Any]) -> dict[str, Any]:
    adapter = get_adapter(params.get("province") or "宁夏")
    return adapter.diagnose_risk(params)


def actual_direction(params: dict[str, Any]) -> dict[str, Any]:
    adapter = get_adapter(params.get("province") or "宁夏")
    return adapter.actual_direction(params)


def actual_directions_for_date(target_date: str, province: Any = "宁夏") -> dict[str, dict[str, Any]]:
    adapter = get_adapter(province)
    return adapter.actual_directions_for_date(target_date)


def get_last_logs(province: Any = "宁夏") -> list[dict[str, str]]:
    try:
        return list(get_adapter(province).get_last_logs())
    except Exception:
        return []


def get_last_error(province: Any = "宁夏") -> str:
    try:
        return str(get_adapter(province).get_last_error())
    except Exception as exc:  # noqa: BLE001
        return str(exc)
