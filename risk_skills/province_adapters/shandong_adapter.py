from __future__ import annotations

import hashlib
import os
import time
import uuid
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import bindparam, create_engine, text

from ..ens_weather_feature import (
    ENS_WEATHER_COLUMNS,
    get_last_error as get_ens_weather_last_error,
    get_last_table as get_ens_weather_last_table,
    load_ens_weather_features,
)
from ..normalizer import normalize_risk_result
from .ningxia_adapter import (
    RULES as BASE_RULES,
    RealEmptyError,
    RiskSkillError,
    _build_raw_item,
    _classify_day_type,
    _filter_by_rule as _base_filter_by_rule,
    _within_pct_band,
    _quarter,
    all_day_hours,
    display_timepoint,
    normalize_date,
    normalize_hour,
)


RULES: dict[str, dict[str, Any]] = {
    **BASE_RULES,
    "F": {
        "rule_id": "F",
        "rule_name": "F 同年+直调公用火电出清+竞价空间",
        "date_scope": "same_year",
        "holiday_mode": "split",
        "primary_factor": "public_thermal_clearing",
        "secondary_factor": "bidding_space",
        "fallback_policy": "relax_public_thermal_then_bidding_space",
    },
}

DEFAULT_DB_URIS = [
    (
        "mysql+pymysql://yn_read:fI0ncGTY"
        "@rr-2ze4676ydyl6yr103ko.mysql.rds.aliyuncs.com:3306/db_sd"
        "?charset=utf8mb4&connect_timeout=5"
    ),
    (
        "mysql+pymysql://algo_research_w:yclZctVI9ah2"
        "@rm-2ze9171i0ue6n49qxgo.mysql.rds.aliyuncs.com:3306/db_sd"
        "?charset=utf8mb4&connect_timeout=5"
    ),
]

_ENGINE = None
_LAST_ERROR = ""
_LAST_LOGS: list[dict[str, str]] = []
_DATASET_CACHE: dict[tuple[str, int, bool, int], tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]] = {}


def _log(actor: str, message: str, status: str = "done") -> dict[str, str]:
    item = {
        "id": f"log-{uuid.uuid4().hex[:10]}",
        "timestamp": datetime.now().strftime("%H:%M:%S"),
        "actor": actor,
        "message": message,
        "status": status,
    }
    _LAST_LOGS.append(item)
    return item


def get_last_logs() -> list[dict[str, str]]:
    return list(_LAST_LOGS)


def get_last_error() -> str:
    return _LAST_ERROR


def _reset_logs() -> None:
    _LAST_LOGS.clear()


def _set_error(message: str) -> None:
    global _LAST_ERROR
    _LAST_ERROR = message


def _db_uris() -> list[str]:
    explicit = os.getenv("SD_RISK_DB_URI") or os.getenv("RISK_DB_URI")
    if explicit:
        return [explicit]
    return DEFAULT_DB_URIS


def get_engine():
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE
    last_error = ""
    for uri in _db_uris():
        try:
            engine = create_engine(uri, pool_pre_ping=True, pool_recycle=300, future=True)
            with engine.connect() as conn:
                conn.execute(text("select 1"))
            _ENGINE = engine
            _log("Risk DB", f"真实山东数据库连接成功：{uri.split('@')[-1].split('?')[0]}")
            return _ENGINE
        except Exception as exc:  # noqa: BLE001
            last_error = f"{type(exc).__name__}: {exc}"
            _log("Risk DB", f"山东数据库候选连接失败：{last_error}", "pending")
    _set_error(last_error or "无可用山东数据库连接")
    raise RiskSkillError(f"真实山东数据库连接失败：{last_error}")


def check_available() -> bool:
    _reset_logs()
    try:
        get_engine()
        return True
    except Exception as exc:  # noqa: BLE001
        _set_error(str(exc))
        return False


def _hour_from_time_24(value: Any) -> int | None:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    text_value = str(value).strip()
    if ":" in text_value:
        hour = int(text_value.split(":", 1)[0])
    else:
        hour = int(float(text_value))
    return 24 if hour in {0, 24} else hour


def _hour_from_time_96(value: Any) -> int | None:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    text_value = str(value).strip()
    if ":" in text_value:
        hour_text, minute_text = text_value.split(":", 1)
        hour = int(hour_text)
        minute = int(minute_text)
    else:
        numeric = float(text_value)
        hour = int(numeric)
        minute = int(round((numeric - hour) * 60))
    if hour >= 24:
        return 24
    if hour == 0 and minute == 0:
        return 24
    if minute == 0:
        return hour
    return min(hour + 1, 24)


def _load_price_table(conn, table_name: str, value_name: str, start_date: str, end_date: str) -> pd.DataFrame:
    sql = text(
        f"""
        SELECT
          date,
          time_24,
          AVG(price) AS {value_name}
        FROM {table_name}
        WHERE date BETWEEN :start_date AND :end_date
          AND deleted = 0
        GROUP BY date, time_24
        """
    )
    frame = pd.read_sql(sql, conn, params={"start_date": start_date, "end_date": end_date})
    if frame.empty:
        return pd.DataFrame(columns=["date", "hour", value_name])
    frame["hour"] = frame["time_24"].map(_hour_from_time_24)
    frame = frame.dropna(subset=["hour"])
    frame["hour"] = frame["hour"].astype(int)
    frame[value_name] = pd.to_numeric(frame[value_name], errors="coerce")
    return frame[["date", "hour", value_name]]


def _load_prices(conn, start_date: str, end_date: str) -> pd.DataFrame:
    dayahead = _load_price_table(conn, "t_public_price_dayahead", "dayahead_price", start_date, end_date)
    realtime = _load_price_table(conn, "t_public_price_realtime", "realtime_price", start_date, end_date)
    prices = dayahead.merge(realtime, on=["date", "hour"], how="outer")
    return prices.sort_values(["date", "hour"])


def _series_or_zero(frame: pd.DataFrame, column: str) -> pd.Series:
    if column in frame.columns:
        return pd.to_numeric(frame[column], errors="coerce")
    return pd.Series(0.0, index=frame.index)


def _series_or_fallback(frame: pd.DataFrame, primary: str, fallback: str) -> pd.Series:
    primary_series = pd.to_numeric(frame[primary], errors="coerce") if primary in frame.columns else pd.Series(np.nan, index=frame.index)
    fallback_series = pd.to_numeric(frame[fallback], errors="coerce") if fallback in frame.columns else pd.Series(np.nan, index=frame.index)
    return primary_series.combine_first(fallback_series)


def _load_bidding_actual(conn, start_date: str, end_date: str) -> pd.DataFrame:
    target_types = (
        "全网负荷",
        "直调负荷",
        "联络线受电负荷",
        "地方电厂",
        "风电",
        "光伏",
        "分布式光伏",
        "分布式光伏出力",
    )
    sql = text(
        """
        SELECT
          date,
          time_96,
          type,
          value
        FROM t_public_load_actual_info
        WHERE date BETWEEN :start_date AND :end_date
          AND deleted = 0
          AND type IN :target_types
        """
    ).bindparams(bindparam("target_types", expanding=True))
    rows = pd.read_sql(
        sql,
        conn,
        params={"start_date": start_date, "end_date": end_date, "target_types": target_types},
    )
    if rows.empty:
        return pd.DataFrame(columns=["date", "hour", "bidding_space_hist", "new_energy_hist"])
    rows["hour"] = rows["time_96"].map(_hour_from_time_96)
    rows = rows.dropna(subset=["hour"])
    rows["hour"] = rows["hour"].astype(int)
    rows["value"] = pd.to_numeric(rows["value"], errors="coerce")
    grouped = rows.groupby(["date", "hour", "type"], as_index=False)["value"].mean()
    pivot = grouped.pivot_table(index=["date", "hour"], columns="type", values="value", aggfunc="mean").reset_index()
    load_power = _series_or_fallback(pivot, "全网负荷", "直调负荷")
    tie_line = _series_or_zero(pivot, "联络线受电负荷")
    local_plant = _series_or_zero(pivot, "地方电厂")
    wind = _series_or_zero(pivot, "风电")
    pv = _series_or_zero(pivot, "光伏")
    distributed_pv = _series_or_zero(pivot, "分布式光伏").combine_first(_series_or_zero(pivot, "分布式光伏出力")).fillna(0.0)
    pivot["bidding_space_hist"] = load_power - tie_line - local_plant - wind - pv - distributed_pv
    pivot["new_energy_hist"] = wind + pv + distributed_pv
    pivot["distributed_pv_missing"] = "分布式光伏" not in pivot.columns and "分布式光伏出力" not in pivot.columns
    return pivot[["date", "hour", "bidding_space_hist", "new_energy_hist", "distributed_pv_missing"]]


def _load_bidding_target(conn, target_date: str) -> pd.DataFrame:
    frame = _load_bidding_actual(conn, target_date, target_date)
    if frame.empty:
        return pd.DataFrame(columns=["date", "hour", "bidding_space_tgt", "new_energy_tgt", "distributed_pv_missing"])
    return frame.rename(columns={"bidding_space_hist": "bidding_space_tgt", "new_energy_hist": "new_energy_tgt"})


def _load_public_thermal_clearing(conn, start_date: str, end_date: str) -> pd.DataFrame:
    sql = text(
        """
        SELECT
          target_date AS date,
          time_period,
          energy,
          unit_number
        FROM t_pub_dayahead_multipower_clearing_energy_unit
        WHERE target_date BETWEEN :start_date AND :end_date
          AND type_name = '直调公用火电机组'
        """
    )
    rows = pd.read_sql(sql, conn, params={"start_date": start_date, "end_date": end_date})
    if rows.empty:
        return pd.DataFrame(
            columns=[
                "date",
                "hour",
                "public_thermal_clearing_energy_mwh_hist",
                "public_thermal_unit_count_hist",
            ]
        )
    rows["hour"] = rows["time_period"].map(_hour_from_time_96)
    rows = rows.dropna(subset=["hour"])
    rows["hour"] = rows["hour"].astype(int)
    rows["energy"] = pd.to_numeric(rows["energy"], errors="coerce")
    rows["unit_number"] = pd.to_numeric(rows["unit_number"], errors="coerce")
    grouped = rows.groupby(["date", "hour"], as_index=False).agg(
        public_thermal_clearing_energy_mwh_hist=("energy", "sum"),
        public_thermal_unit_count_hist=("unit_number", "mean"),
    )
    return grouped


def _load_public_thermal_clearing_target(conn, target_date: str) -> pd.DataFrame:
    frame = _load_public_thermal_clearing(conn, target_date, target_date)
    if frame.empty:
        return pd.DataFrame(
            columns=[
                "date",
                "hour",
                "public_thermal_clearing_energy_mwh_tgt",
                "public_thermal_unit_count_tgt",
            ]
        )
    return frame.rename(
        columns={
            "public_thermal_clearing_energy_mwh_hist": "public_thermal_clearing_energy_mwh_tgt",
            "public_thermal_unit_count_hist": "public_thermal_unit_count_tgt",
        }
    )


def _load_dataset(
    target_date: str,
    lookback_days: int = 365,
    *,
    load_ens_weather: bool = False,
    ens_lookback_days: int = 100,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    target_ts = pd.Timestamp(target_date)
    year_start_ts = pd.Timestamp(year=target_ts.year, month=1, day=1)
    start_date = year_start_ts.strftime("%Y-%m-%d")
    history_end_date = (target_ts - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    end_date = target_ts.strftime("%Y-%m-%d")
    cache_key = (target_date, "current_year", start_date, bool(load_ens_weather), int(ens_lookback_days))
    cached = _DATASET_CACHE.get(cache_key)
    if cached:
        hist_cached, target_cached, meta_cached = cached
        return hist_cached.copy(), target_cached.copy(), dict(meta_cached)

    engine = get_engine()
    with engine.connect() as conn:
        prices = _load_prices(conn, start_date, end_date)
        bidding_hist = _load_bidding_actual(conn, start_date, end_date)
        target_bidding = _load_bidding_target(conn, target_date)
        thermal_hist = _load_public_thermal_clearing(conn, start_date, end_date)
        target_thermal = _load_public_thermal_clearing_target(conn, target_date)
    ens_weather = pd.DataFrame()
    if load_ens_weather:
        ens_start_ts = max(year_start_ts, target_ts - pd.Timedelta(days=int(ens_lookback_days)))
        ens_start_date = ens_start_ts.strftime("%Y-%m-%d")
        ens_weather = load_ens_weather_features(ens_start_date, end_date, province="山东")

    if prices.empty:
        raise RealEmptyError("山东真实数据库价格数据为空")
    prices["date"] = pd.to_datetime(prices["date"]).dt.date
    bidding_hist["date"] = pd.to_datetime(bidding_hist["date"]).dt.date if not bidding_hist.empty else []
    target_bidding["date"] = pd.to_datetime(target_bidding["date"]).dt.date if not target_bidding.empty else []
    thermal_hist["date"] = pd.to_datetime(thermal_hist["date"]).dt.date if not thermal_hist.empty else []
    target_thermal["date"] = pd.to_datetime(target_thermal["date"]).dt.date if not target_thermal.empty else []

    hist = prices.dropna(subset=["dayahead_price", "realtime_price"]).copy()
    hist = hist.loc[pd.to_datetime(hist["date"]) < target_ts].copy()
    hist = hist.merge(bidding_hist, on=["date", "hour"], how="left")
    hist = hist.merge(thermal_hist, on=["date", "hour"], how="left")
    hist["delta_p"] = pd.to_numeric(hist["dayahead_price"], errors="coerce") - pd.to_numeric(
        hist["realtime_price"], errors="coerce"
    )
    hist["month"] = pd.to_datetime(hist["date"]).dt.month
    hist["quarter"] = hist["month"].map(_quarter)
    hist["day_type"] = pd.to_datetime(hist["date"]).dt.date.map(_classify_day_type)
    hist["bidding_space_hist"] = pd.to_numeric(hist.get("bidding_space_hist"), errors="coerce")
    hist["new_energy_hist"] = pd.to_numeric(hist.get("new_energy_hist"), errors="coerce")
    hist["public_thermal_clearing_energy_mwh_hist"] = pd.to_numeric(
        hist.get("public_thermal_clearing_energy_mwh_hist"), errors="coerce"
    )
    hist["public_thermal_unit_count_hist"] = pd.to_numeric(hist.get("public_thermal_unit_count_hist"), errors="coerce")
    if not ens_weather.empty:
        ens_weather["date"] = pd.to_datetime(ens_weather["date"]).dt.date
        hist = hist.merge(ens_weather, on=["date", "hour"], how="left")
    else:
        for column in ENS_WEATHER_COLUMNS:
            hist[column] = np.nan

    target = prices.loc[pd.to_datetime(prices["date"]) == target_ts].copy()
    if target.empty:
        target = pd.DataFrame({"date": [target_ts.date()] * 24, "hour": all_day_hours()})
    target = target.merge(target_bidding, on=["date", "hour"], how="left")
    target = target.merge(target_thermal, on=["date", "hour"], how="left")
    if not ens_weather.empty:
        target = target.merge(ens_weather, on=["date", "hour"], how="left")
    else:
        for column in ENS_WEATHER_COLUMNS:
            target[column] = np.nan
    target["month"] = target_ts.month
    target["quarter"] = _quarter(target_ts.month)
    target["day_type"] = _classify_day_type(target_ts.date())
    if "dayahead_price" not in target:
        target["dayahead_price"] = np.nan
    if "realtime_price" not in target:
        target["realtime_price"] = np.nan
    target["bidding_space_tgt"] = pd.to_numeric(target.get("bidding_space_tgt"), errors="coerce")
    target["new_energy_tgt"] = pd.to_numeric(target.get("new_energy_tgt"), errors="coerce")
    target["public_thermal_clearing_energy_mwh_tgt"] = pd.to_numeric(
        target.get("public_thermal_clearing_energy_mwh_tgt"), errors="coerce"
    )
    target["public_thermal_unit_count_tgt"] = pd.to_numeric(target.get("public_thermal_unit_count_tgt"), errors="coerce")
    missing_distributed = bool(
        (not bidding_hist.empty and bidding_hist.get("distributed_pv_missing", pd.Series([False])).fillna(False).any())
        or (not target_bidding.empty and target_bidding.get("distributed_pv_missing", pd.Series([False])).fillna(False).any())
    )
    meta = {
        "start_date": start_date,
        "end_date": end_date,
        "history_start_date": start_date,
        "history_end_date": history_end_date,
        "sample_window_mode": "current_year",
        "actual_history_days_loaded": int(pd.Series(hist["date"]).nunique()) if not hist.empty else 0,
        "actual_sample_count_before_filter": int(len(hist)),
        "ens_weather_available": bool(not ens_weather.empty),
        "ens_weather_source_table": get_ens_weather_last_table(),
        "ens_weather_last_error": get_ens_weather_last_error() if load_ens_weather else "",
        "bidding_space_formula": "全网负荷 - 联络线受电负荷 - 地方电厂 - 风电 - 光伏 - 分布式光伏",
        "distributed_pv_missing": missing_distributed,
        "public_thermal_clearing_available": bool(not thermal_hist.empty),
        "public_thermal_clearing_source_table": "t_pub_dayahead_multipower_clearing_energy_unit",
    }
    _DATASET_CACHE[cache_key] = (hist.copy(), target.copy(), dict(meta))
    if len(_DATASET_CACHE) > 20:
        _DATASET_CACHE.pop(next(iter(_DATASET_CACHE)))
    return hist, target, meta


def _resolve_rule(rule_version: str | None) -> dict[str, Any]:
    text_value = str(rule_version or "auto")
    for rule_id, rule in sorted(RULES.items(), key=lambda item: len(item[0]), reverse=True):
        if text_value == rule_id or text_value.startswith(rule_id):
            return rule
    return RULES["A"]


def _filter_by_rule(hist: pd.DataFrame, target_row: pd.Series, rule: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    primary = rule.get("primary_factor")
    secondary = rule.get("secondary_factor")
    if primary != "public_thermal_clearing" and secondary != "public_thermal_clearing":
        return _base_filter_by_rule(hist, target_row, rule)

    stage = hist.copy()
    counts: dict[str, Any] = {"initial_samples": int(len(stage))}
    if rule["date_scope"] == "same_month":
        stage = stage.loc[stage["month"] == int(target_row["month"])].copy()
    elif rule["date_scope"] == "same_quarter":
        stage = stage.loc[stage["quarter"] == int(target_row["quarter"])].copy()
    elif rule["date_scope"] == "same_year":
        stage = stage.loc[pd.to_datetime(stage["date"]).dt.year == pd.Timestamp(target_row["date"]).year].copy()
    elif rule["date_scope"] == "recent_90_days":
        cutoff = pd.Timestamp(target_row["date"]) - pd.Timedelta(days=90)
        stage = stage.loc[pd.to_datetime(stage["date"]) >= cutoff].copy()
    counts["date_range_filtered_samples"] = int(len(stage))

    if rule.get("holiday_mode") == "split":
        stage = stage.loc[stage["day_type"] == str(target_row["day_type"])].copy()
    counts["holiday_filtered_samples"] = int(len(stage))

    stage = stage.loc[stage["hour"] == int(target_row["hour"])].copy()
    counts["same_hour_samples"] = int(len(stage))

    selected = stage
    fallback_triggered = False
    thermal_tolerances = (0.12, 0.18, 0.28, 0.40)
    bidding_space_tolerances = (0.15, 0.20, 0.30, 0.45)
    for idx, tolerance in enumerate(thermal_tolerances):
        candidate = stage
        candidate = candidate.loc[
            _within_pct_band(
                candidate["public_thermal_clearing_energy_mwh_hist"],
                target_row.get("public_thermal_clearing_energy_mwh_tgt"),
                tolerance,
            )
        ].copy()
        candidate = candidate.loc[
            _within_pct_band(
                candidate["public_thermal_unit_count_hist"],
                target_row.get("public_thermal_unit_count_tgt"),
                tolerance,
            )
        ].copy()
        counts["public_thermal_clearing_filtered_samples"] = int(len(candidate))

        if secondary == "bidding_space" and len(candidate) > 0:
            candidate = candidate.loc[
                _within_pct_band(
                    candidate["bidding_space_hist"],
                    target_row.get("bidding_space_tgt"),
                    bidding_space_tolerances[idx],
                )
            ].copy()
            counts["bidding_space_filtered_samples"] = int(len(candidate))
        elif secondary == "renewable" and len(candidate) >= 50:
            candidate = candidate.loc[_within_pct_band(candidate["new_energy_hist"], target_row.get("new_energy_tgt"), 0.15)].copy()
            counts["renewable_filtered_samples"] = int(len(candidate))

        selected = candidate
        fallback_triggered = idx > 0
        if len(selected) >= 20:
            break

    same_hour_count = int(counts.get("same_hour_samples", len(stage)))
    counts.setdefault("bidding_space_filtered_samples", int(counts.get("public_thermal_clearing_filtered_samples", same_hour_count)))
    counts.setdefault("renewable_filtered_samples", int(counts.get("bidding_space_filtered_samples", same_hour_count)))
    counts.setdefault("ens_weather_filtered_samples", int(len(selected)))
    if selected.empty and not stage.empty:
        selected = stage.copy()
        fallback_triggered = True
        counts["fallback_reason"] = "火电出清+竞价空间匹配后样本为空，已退回同日期范围/同日类型/同小时样本"
        counts["public_thermal_clearing_filtered_samples"] = int(len(selected))
        counts["bidding_space_filtered_samples"] = int(len(selected))
        counts["renewable_filtered_samples"] = int(len(selected))
        counts["ens_weather_filtered_samples"] = int(len(selected))
    counts["fallback_triggered"] = fallback_triggered
    if fallback_triggered and not counts.get("fallback_reason"):
        counts["fallback_reason"] = "火电出清+竞价空间相似样本不足，已放宽火电电量/台数及竞价空间匹配区间"
    counts["public_thermal_clearing_filter_applied"] = True
    counts["public_thermal_clearing_note"] = "使用日前直调公用火电机组出清电量(MWh)、台数，并叠加竞价空间做相似筛选"
    return selected.sort_values(["date", "hour"]), counts


def query_risk(params: dict[str, Any]) -> dict[str, Any]:
    _reset_logs()
    started = time.perf_counter()
    province = "山东"
    target_date = normalize_date(params.get("target_date") or datetime.now().strftime("%Y-%m-%d"))
    requested_hour = normalize_hour(params.get("timepoint") or "all")
    rule = _resolve_rule(params.get("rule_version"))
    _log("Risk Skill", f"query_risk started province=山东, target_date={target_date}, timepoint={params.get('timepoint')}, rule={rule['rule_id']}")

    needs_ens_weather = rule.get("primary_factor") == "ens_weather" or rule.get("secondary_factor") == "ens_weather"
    hist, target, meta = _load_dataset(
        target_date,
        lookback_days=int(params.get("lookback_days") or 365),
        load_ens_weather=needs_ens_weather,
        ens_lookback_days=int(params.get("ens_lookback_days") or 100),
    )
    _log("Risk Skill", f"山东样本窗口：{meta.get('history_start_date')} 至 {meta.get('history_end_date')}（仅标的日所在自然年）")
    if hist.empty:
        raise RealEmptyError("山东真实 Risk Skill 已执行，但历史样本为空")

    hours = [requested_hour] if requested_hour is not None else all_day_hours()
    raw_items: list[dict[str, Any]] = []
    for hour in hours:
        row_df = target.loc[target["hour"] == int(hour)].copy()
        if row_df.empty:
            row_df = pd.DataFrame(
                [
                    {
                        "date": pd.Timestamp(target_date).date(),
                        "hour": hour,
                        "month": pd.Timestamp(target_date).month,
                        "quarter": _quarter(pd.Timestamp(target_date).month),
                        "day_type": _classify_day_type(pd.Timestamp(target_date).date()),
                    }
                ]
            )
        target_row = row_df.iloc[0]
        selected, counts = _filter_by_rule(hist, target_row, rule)
        if meta.get("distributed_pv_missing"):
            counts["fallback_detail"] = "山东 t_public_load_actual_info 未发现分布式光伏 type，竞价空间暂按分布式光伏=0 处理"
        raw_items.append(
            _build_raw_item(
                province=province,
                target_date=target_date,
                target_row=target_row,
                selected=selected,
                counts=counts,
                rule=rule,
                meta=meta,
            )
        )
        if meta.get("distributed_pv_missing"):
            raw_items[-1]["diagnostics"]["fallback_detail"] = counts["fallback_detail"]
            raw_items[-1]["diagnostics"]["bidding_space_formula"] = meta["bidding_space_formula"]
        else:
            raw_items[-1]["diagnostics"]["bidding_space_formula"] = meta.get("bidding_space_formula")
        raw_items[-1]["diagnostics"]["target_bidding_space_mw"] = (
            None
            if pd.isna(target_row.get("bidding_space_tgt"))
            else round(float(target_row.get("bidding_space_tgt")), 3)
        )
        raw_items[-1]["diagnostics"]["public_thermal_clearing_available"] = meta.get("public_thermal_clearing_available")
        raw_items[-1]["diagnostics"]["public_thermal_clearing_source_table"] = meta.get("public_thermal_clearing_source_table")
        raw_items[-1]["diagnostics"]["public_thermal_clearing_filter_applied"] = bool(
            counts.get("public_thermal_clearing_filter_applied")
        )
        raw_items[-1]["diagnostics"]["public_thermal_clearing_filtered_samples"] = int(
            counts.get("public_thermal_clearing_filtered_samples", len(selected))
        )
        raw_items[-1]["diagnostics"]["public_thermal_clearing_note"] = counts.get("public_thermal_clearing_note", "")
        raw_items[-1]["diagnostics"]["target_public_thermal_clearing_energy_mwh"] = (
            None
            if pd.isna(target_row.get("public_thermal_clearing_energy_mwh_tgt"))
            else round(float(target_row.get("public_thermal_clearing_energy_mwh_tgt")), 3)
        )
        raw_items[-1]["diagnostics"]["target_public_thermal_unit_count"] = (
            None
            if pd.isna(target_row.get("public_thermal_unit_count_tgt"))
            else round(float(target_row.get("public_thermal_unit_count_tgt")), 3)
        )
        raw_items[-1]["diagnostics"]["sample_window_mode"] = meta.get("sample_window_mode", "current_year")
        raw_items[-1]["diagnostics"]["sample_window_start_date"] = meta.get("history_start_date")
        raw_items[-1]["diagnostics"]["sample_window_end_date"] = meta.get("history_end_date")
        _log("Risk Skill", f"{display_timepoint(int(hour))} 执行完成，样本数={raw_items[-1]['sample_count']}", "done")

    source = "real_empty" if all(item["sample_count"] == 0 for item in raw_items) else "real"
    elapsed = time.perf_counter() - started
    request_key = f"{province}-{target_date}-{params.get('timepoint')}-{rule['rule_id']}"
    raw = {
        "request_id": f"risk-query-{hashlib.sha1(request_key.encode()).hexdigest()[:12]}",
        "province": province,
        "target_date": target_date,
        "rule_version": rule["rule_name"],
        "selected_rule_version": rule["rule_name"],
        "source": source,
        "status": "done",
        "effective_sample_window": {
            "mode": "current_year",
            "start_date": meta.get("history_start_date"),
            "end_date": meta.get("history_end_date"),
            "rule": rule,
        },
        "actual_history_days_loaded": meta.get("actual_history_days_loaded"),
        "actual_sample_count_before_filter": meta.get("actual_sample_count_before_filter"),
        "used_full_history": False,
        "fallback_detail": "分布式光伏字段缺失，山东竞价空间暂按分布式光伏=0" if meta.get("distributed_pv_missing") else "",
        "items": raw_items,
        "logs": [*_LAST_LOGS, _log("Risk Skill", f"query_risk finished source={source}, elapsed={elapsed:.2f}s")],
    }
    return normalize_risk_result(raw, {"province": province, "target_date": target_date, "rule_version": rule["rule_name"]})


def diagnose_risk(params: dict[str, Any]) -> dict[str, Any]:
    response = query_risk(params)
    timepoint = params.get("timepoint")
    item = response["items"][0] if response["items"] else None
    if timepoint and str(timepoint).lower() not in {"all", "全日"}:
        item = next((candidate for candidate in response["items"] if candidate["timepoint"] == timepoint), item)
    diagnostics = item["diagnostics"] if item else {}
    return {
        "province": response["province"],
        "target_date": response["target_date"],
        "timepoint": item["timepoint"] if item else str(timepoint or ""),
        "source": response["source"],
        "diagnostics": diagnostics,
        "logs": response.get("logs", []),
    }


def actual_direction(params: dict[str, Any]) -> dict[str, Any]:
    target_date = normalize_date(params.get("target_date"))
    hour = normalize_hour(params.get("timepoint"))
    if hour is None:
        raise RiskSkillError("actual_direction 需要单时点")
    actuals = actual_directions_for_date(target_date)
    result = actuals.get(display_timepoint(hour))
    if not result:
        raise RealEmptyError("缺少山东真实日前/实时价格，无法计算实际方向")
    return result


def actual_directions_for_date(target_date: str) -> dict[str, dict[str, Any]]:
    target_date = normalize_date(target_date)
    engine = get_engine()
    with engine.connect() as conn:
        prices = _load_prices(conn, target_date, target_date)
    results: dict[str, dict[str, Any]] = {}
    if prices.empty:
        return results
    for _, row in prices.dropna(subset=["dayahead_price", "realtime_price"]).iterrows():
        hour = int(row["hour"])
        dayahead = float(row["dayahead_price"])
        realtime = float(row["realtime_price"])
        spread = dayahead - realtime
        if spread > 0:
            direction = "positive"
        elif spread < 0:
            direction = "negative"
        else:
            direction = "neutral"
        results[display_timepoint(hour)] = {
            "target_date": target_date,
            "timepoint": display_timepoint(hour),
            "dayahead_price": dayahead,
            "realtime_price": realtime,
            "spread": spread,
            "actual_direction": direction,
        }
    return results
