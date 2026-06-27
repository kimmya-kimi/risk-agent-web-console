from __future__ import annotations

import hashlib
import os
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text

from ..ens_weather_feature import (
    ENS_WEATHER_COLUMNS,
    ENS_WEATHER_SCALES,
    get_last_error as get_ens_weather_last_error,
    get_last_table as get_ens_weather_last_table,
    load_ens_weather_features,
)
from ..normalizer import normalize_risk_result


RULES: dict[str, dict[str, Any]] = {
    "A": {
        "rule_id": "A",
        "rule_name": "A 同月+节假日分开+竞价空间优先",
        "date_scope": "same_month",
        "holiday_mode": "split",
        "primary_factor": "bidding_space",
        "secondary_factor": "renewable",
        "fallback_policy": "relax_bidding_space_first",
    },
    "B": {
        "rule_id": "B",
        "rule_name": "B 同季+竞价空间优先",
        "date_scope": "same_quarter",
        "holiday_mode": "none",
        "primary_factor": "bidding_space",
        "secondary_factor": "renewable",
        "fallback_policy": "relax_bidding_space_first",
    },
    "C": {
        "rule_id": "C",
        "rule_name": "C 近90天+竞价空间",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "bidding_space",
        "secondary_factor": None,
        "fallback_policy": "relax_bidding_space_first",
    },
    "D": {
        "rule_id": "D",
        "rule_name": "D 同月+新能源优先",
        "date_scope": "same_month",
        "holiday_mode": "split",
        "primary_factor": "renewable",
        "secondary_factor": "bidding_space",
        "fallback_policy": "relax_renewable_first",
    },
    "E": {
        "rule_id": "E",
        "rule_name": "E 近90天+ENS气象相似",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (0.75, 1.0, 1.35, 1.8),
    },
    "E1": {
        "rule_id": "E1",
        "rule_name": "E1 近90天+ENS气象相似-严格",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (0.45, 0.60, 0.80, 1.10),
    },
    "E2": {
        "rule_id": "E2",
        "rule_name": "E2 近90天+ENS气象相似-中等",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (0.75, 1.0, 1.35, 1.8),
    },
    "E3": {
        "rule_id": "E3",
        "rule_name": "E3 近90天+ENS气象相似-宽松",
        "date_scope": "recent_90_days",
        "holiday_mode": "none",
        "primary_factor": "ens_weather",
        "secondary_factor": None,
        "fallback_policy": "relax_ens_weather_first",
        "ens_weather_thresholds": (1.10, 1.45, 1.90, 2.50),
    },
}

DEFAULT_DB_URIS = [
    (
        "mysql+pymysql://yn_read:fI0ncGTY"
        "@rr-2ze4676ydyl6yr103ko.mysql.rds.aliyuncs.com:3306/db_nx"
        "?charset=utf8mb4&connect_timeout=5"
    ),
    (
        "mysql+pymysql://algo_research_w:yclZctVI9ah2"
        "@rm-2ze9171i0ue6n49qxgo.mysql.rds.aliyuncs.com:3306/db_nx"
        "?charset=utf8mb4&connect_timeout=5"
    ),
]

_ENGINE = None
_LAST_ERROR = ""
_LAST_LOGS: list[dict[str, str]] = []
_DATASET_CACHE: dict[tuple[str, int, bool, int], tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]] = {}


class RiskSkillError(RuntimeError):
    pass


class RealEmptyError(RiskSkillError):
    pass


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
    explicit = os.getenv("NX_RISK_DB_URI") or os.getenv("RISK_DB_URI")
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
            _log("Risk DB", f"真实宁夏数据库连接成功：{uri.split('@')[-1].split('?')[0]}")
            return _ENGINE
        except Exception as exc:  # noqa: BLE001
            last_error = f"{type(exc).__name__}: {exc}"
            _log("Risk DB", f"数据库候选连接失败：{last_error}", "pending")
    _set_error(last_error or "无可用数据库连接")
    raise RiskSkillError(f"真实数据库连接失败：{last_error}")


def check_available() -> bool:
    _reset_logs()
    try:
        get_engine()
        return True
    except Exception as exc:  # noqa: BLE001
        _set_error(str(exc))
        return False


def normalize_date(value: Any) -> str:
    return pd.Timestamp(str(value).replace("/", "-")).strftime("%Y-%m-%d")


def normalize_hour(value: Any) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in {"all", "全日"}:
        return None
    if ":" in text:
        hour = int(text.split(":", 1)[0])
        if hour == 0:
            return 24
        return hour
    hour = int(float(text))
    if hour == 0:
        return 24
    if 1 <= hour <= 24:
        return hour
    raise ValueError(f"非法时点: {value}")


def display_timepoint(hour: int) -> str:
    return "00:00" if int(hour) == 24 else f"{int(hour):02d}:00"


def all_day_hours() -> list[int]:
    """Return display-oriented trading hours: 00:00 first, then 01:00-23:00."""
    return [24, *range(1, 24)]


def _quarter(month: int) -> int:
    return (int(month) - 1) // 3 + 1


def _classify_day_type(day: date) -> str:
    try:
        import chinese_calendar as cc

        is_holiday, holiday_name = cc.get_holiday_detail(day)
        if is_holiday and holiday_name is not None:
            return "holiday"
        if pd.Timestamp(day).dayofweek >= 5 and holiday_name is None:
            return "weekend"
        return "workday"
    except Exception:
        return "weekend" if pd.Timestamp(day).dayofweek >= 5 else "workday"


def _time_to_hour_expr(column: str = "time_period") -> str:
    return f"""
        CASE
          WHEN {column} = '24:00' THEN 24
          WHEN LOCATE(':', {column}) > 0 THEN CAST(SUBSTRING_INDEX({column}, ':', 1) AS UNSIGNED)
          ELSE CAST({column} AS UNSIGNED)
        END
    """


def _load_prices(conn, start_date: str, end_date: str) -> pd.DataFrame:
    sql = text(
        f"""
        SELECT
          info_date AS date,
          {_time_to_hour_expr('time_period')} AS hour,
          AVG(CASE WHEN spot_type = 1 THEN spot_price END) AS dayahead_price,
          AVG(CASE WHEN spot_type = 2 THEN spot_price END) AS realtime_price
        FROM t_pub_spot_price
        WHERE info_date BETWEEN :start_date AND :end_date
        GROUP BY info_date, hour
        ORDER BY info_date, hour
        """
    )
    return pd.read_sql(sql, conn, params={"start_date": start_date, "end_date": end_date})


def _load_bidding_actual(conn, start_date: str, end_date: str) -> pd.DataFrame:
    sql = text(
        f"""
        SELECT
          target_date AS date,
          {_time_to_hour_expr('time_period')} AS hour,
          AVG(load_power_actual) AS load_power_actual,
          AVG(ne_power_actual) AS new_energy_hist,
          AVG(interchange_power_actual) AS interchange_power_actual,
          AVG(nonmarket_genunit_power_actual) AS nonmarket_genunit_power_actual,
          AVG(hydro_pumpedstorage_power_actual) AS hydro_pumpedstorage_power_actual
        FROM t_pub_bidding_space_actual
        WHERE target_date BETWEEN :start_date AND :end_date
          AND province = '宁夏'
        GROUP BY target_date, hour
        ORDER BY target_date, hour
        """
    )
    df = pd.read_sql(sql, conn, params={"start_date": start_date, "end_date": end_date})
    if df.empty:
        return df
    for col in [
        "load_power_actual",
        "new_energy_hist",
        "interchange_power_actual",
        "nonmarket_genunit_power_actual",
        "hydro_pumpedstorage_power_actual",
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    df["bidding_space_hist"] = (
        df["load_power_actual"]
        - df["new_energy_hist"]
        + df["interchange_power_actual"]
        - df["nonmarket_genunit_power_actual"]
        - df["hydro_pumpedstorage_power_actual"]
    )
    return df[["date", "hour", "bidding_space_hist", "new_energy_hist"]]


def _load_bidding_target(conn, target_date: str) -> pd.DataFrame:
    sql = text(
        f"""
        SELECT
          target_date AS date,
          {_time_to_hour_expr('time_period')} AS hour,
          AVG(load_power_dayahead) AS load_power_dayahead,
          AVG(ne_power_dayahead) AS new_energy_tgt,
          AVG(interchange_forecast_power_dayahead) AS interchange_forecast_power_dayahead,
          AVG(nonmarket_genunit_power_dayahead) AS nonmarket_genunit_power_dayahead,
          AVG(hydro_pumpedstorage_power_dayahead) AS hydro_pumpedstorage_power_dayahead
        FROM t_pub_bidding_space_dayahead
        WHERE target_date = :target_date
          AND province = '宁夏'
        GROUP BY target_date, hour
        ORDER BY hour
        """
    )
    df = pd.read_sql(sql, conn, params={"target_date": target_date})
    if df.empty:
        return df
    for col in [
        "load_power_dayahead",
        "new_energy_tgt",
        "interchange_forecast_power_dayahead",
        "nonmarket_genunit_power_dayahead",
        "hydro_pumpedstorage_power_dayahead",
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["bidding_space_tgt"] = (
        df["load_power_dayahead"].fillna(0.0)
        - df["new_energy_tgt"].fillna(0.0)
        + df["interchange_forecast_power_dayahead"].fillna(0.0)
        - df["nonmarket_genunit_power_dayahead"].fillna(0.0)
        - df["hydro_pumpedstorage_power_dayahead"].fillna(0.0)
    )
    return df[["date", "hour", "bidding_space_tgt", "new_energy_tgt"]]


def _load_dataset(
    target_date: str,
    lookback_days: int = 365,
    *,
    load_ens_weather: bool = False,
    ens_lookback_days: int = 100,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    cache_key = (target_date, int(lookback_days), bool(load_ens_weather), int(ens_lookback_days))
    cached = _DATASET_CACHE.get(cache_key)
    if cached:
        hist_cached, target_cached, meta_cached = cached
        return hist_cached.copy(), target_cached.copy(), dict(meta_cached)

    target_ts = pd.Timestamp(target_date)
    start_date = (target_ts - pd.Timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    end_date = target_ts.strftime("%Y-%m-%d")
    engine = get_engine()
    with engine.connect() as conn:
        prices = _load_prices(conn, start_date, end_date)
        bidding_hist = _load_bidding_actual(conn, start_date, end_date)
        target_bidding = _load_bidding_target(conn, target_date)
    ens_weather = pd.DataFrame()
    if load_ens_weather:
        ens_start_date = (target_ts - pd.Timedelta(days=min(int(lookback_days), int(ens_lookback_days)))).strftime("%Y-%m-%d")
        ens_weather = load_ens_weather_features(ens_start_date, end_date, province="宁夏")

    if prices.empty:
        raise RealEmptyError("真实数据库价格数据为空")
    prices["date"] = pd.to_datetime(prices["date"]).dt.date
    bidding_hist["date"] = pd.to_datetime(bidding_hist["date"]).dt.date if not bidding_hist.empty else []
    target_bidding["date"] = pd.to_datetime(target_bidding["date"]).dt.date if not target_bidding.empty else []

    hist = prices.dropna(subset=["dayahead_price", "realtime_price"]).copy()
    hist = hist.loc[pd.to_datetime(hist["date"]) < target_ts].copy()
    hist = hist.merge(bidding_hist, on=["date", "hour"], how="left")
    hist["delta_p"] = pd.to_numeric(hist["dayahead_price"], errors="coerce") - pd.to_numeric(
        hist["realtime_price"], errors="coerce"
    )
    hist["month"] = pd.to_datetime(hist["date"]).dt.month
    hist["quarter"] = hist["month"].map(_quarter)
    hist["day_type"] = pd.to_datetime(hist["date"]).dt.date.map(_classify_day_type)
    hist["bidding_space_hist"] = pd.to_numeric(hist["bidding_space_hist"], errors="coerce")
    hist["new_energy_hist"] = pd.to_numeric(hist["new_energy_hist"], errors="coerce")
    if not ens_weather.empty:
        ens_weather["date"] = pd.to_datetime(ens_weather["date"]).dt.date
        hist = hist.merge(ens_weather, on=["date", "hour"], how="left")
    else:
        for column in ENS_WEATHER_COLUMNS:
            hist[column] = np.nan

    target = prices.loc[pd.to_datetime(prices["date"]) == target_ts].copy()
    if target.empty:
        target = pd.DataFrame({"date": [target_ts.date()] * 24, "hour": list(range(1, 25))})
    target = target.merge(target_bidding, on=["date", "hour"], how="left")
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
    meta = {
        "start_date": start_date,
        "end_date": end_date,
        "actual_history_days_loaded": int(pd.Series(hist["date"]).nunique()) if not hist.empty else 0,
        "actual_sample_count_before_filter": int(len(hist)),
        "ens_weather_available": bool(not ens_weather.empty),
        "ens_weather_source_table": get_ens_weather_last_table(),
        "ens_weather_last_error": get_ens_weather_last_error() if load_ens_weather else "",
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


def _within_pct_band(series: pd.Series, target_value: float | None, pct: float) -> pd.Series:
    if target_value is None or not np.isfinite(target_value):
        return pd.Series(True, index=series.index)
    values = pd.to_numeric(series, errors="coerce")
    if values.notna().sum() == 0:
        return pd.Series(True, index=series.index)
    tolerance = abs(float(target_value)) * pct
    if tolerance <= 1e-9:
        return values.sub(float(target_value)).abs() <= 1e-9
    return values.between(float(target_value) - tolerance, float(target_value) + tolerance)


def _within_ens_weather_similarity(
    frame: pd.DataFrame,
    target_row: pd.Series,
    threshold: float,
) -> tuple[pd.Series, str]:
    distances: list[pd.Series] = []
    used_columns: list[str] = []
    for column in ENS_WEATHER_COLUMNS:
        if column not in frame.columns:
            continue
        target_value = pd.to_numeric(target_row.get(column), errors="coerce")
        if pd.isna(target_value):
            continue
        values = pd.to_numeric(frame[column], errors="coerce")
        if values.notna().sum() == 0:
            continue
        scale = ENS_WEATHER_SCALES[column]
        distances.append(values.sub(float(target_value)).abs() / scale)
        used_columns.append(column)
    if not distances:
        return pd.Series(True, index=frame.index), "ENS气象数据缺失，未执行气象相似筛选"
    distance_df = pd.concat(distances, axis=1)
    valid_metric_count = distance_df.notna().sum(axis=1)
    mean_distance = distance_df.mean(axis=1, skipna=True)
    mask = mean_distance.le(threshold) & valid_metric_count.ge(min(2, len(used_columns)))
    return mask.fillna(False), f"ENS气象相似筛选已使用 {len(used_columns)} 个气象指标"


def _filter_by_rule(hist: pd.DataFrame, target_row: pd.Series, rule: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    stage = hist.copy()
    counts: dict[str, Any] = {"initial_samples": int(len(stage))}
    if rule["date_scope"] == "same_month":
        stage = stage.loc[stage["month"] == int(target_row["month"])].copy()
    elif rule["date_scope"] == "same_quarter":
        stage = stage.loc[stage["quarter"] == int(target_row["quarter"])].copy()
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
    factor_counts: dict[str, int] = {}
    fallback_triggered = False
    primary = rule.get("primary_factor")
    secondary = rule.get("secondary_factor")
    tolerances = (0.15, 0.20, 0.30, 0.45)
    weather_thresholds = tuple(rule.get("ens_weather_thresholds") or (0.75, 1.0, 1.35, 1.8))
    for idx, tolerance in enumerate(tolerances):
        candidate = stage
        if primary == "bidding_space":
            candidate = candidate.loc[_within_pct_band(candidate["bidding_space_hist"], target_row.get("bidding_space_tgt"), tolerance)].copy()
            factor_counts["bidding_space_filtered_samples"] = int(len(candidate))
        elif primary == "renewable":
            candidate = candidate.loc[_within_pct_band(candidate["new_energy_hist"], target_row.get("new_energy_tgt"), tolerance)].copy()
            factor_counts["renewable_filtered_samples"] = int(len(candidate))
        elif primary == "ens_weather" and len(candidate) > 0:
            mask, note = _within_ens_weather_similarity(candidate, target_row, weather_thresholds[idx])
            filtered = candidate.loc[mask].copy()
            factor_counts["ens_weather_filtered_samples"] = int(len(filtered))
            counts["ens_weather_similarity_note"] = note
            counts["ens_weather_filter_threshold"] = weather_thresholds[idx]
            candidate = filtered

        if secondary == "renewable" and len(candidate) >= 50:
            candidate = candidate.loc[_within_pct_band(candidate["new_energy_hist"], target_row.get("new_energy_tgt"), 0.15)].copy()
            factor_counts["renewable_filtered_samples"] = int(len(candidate))
        elif secondary == "bidding_space" and len(candidate) >= 50:
            candidate = candidate.loc[_within_pct_band(candidate["bidding_space_hist"], target_row.get("bidding_space_tgt"), 0.20)].copy()
            factor_counts["bidding_space_filtered_samples"] = int(len(candidate))
        elif secondary == "ens_weather" and len(candidate) > 0:
            mask, note = _within_ens_weather_similarity(candidate, target_row, weather_thresholds[idx])
            filtered = candidate.loc[mask].copy()
            factor_counts["ens_weather_filtered_samples"] = int(len(filtered))
            counts["ens_weather_similarity_note"] = note
            counts["ens_weather_filter_threshold"] = weather_thresholds[idx]
            candidate = filtered

        selected = candidate
        fallback_triggered = idx > 0
        if len(selected) >= 20:
            break

    same_hour_count = int(counts.get("same_hour_samples", len(stage)))
    if primary != "bidding_space" and secondary != "bidding_space":
        counts.setdefault("bidding_space_filtered_samples", same_hour_count)
    else:
        counts.setdefault("bidding_space_filtered_samples", factor_counts.get("bidding_space_filtered_samples", int(len(selected))))
    if primary != "renewable" and secondary != "renewable":
        counts.setdefault("renewable_filtered_samples", int(counts.get("bidding_space_filtered_samples", same_hour_count)))
    else:
        counts.setdefault("renewable_filtered_samples", factor_counts.get("renewable_filtered_samples", int(len(selected))))
    counts.setdefault("ens_weather_filtered_samples", factor_counts.get("ens_weather_filtered_samples", int(len(selected))))
    if selected.empty and not stage.empty:
        selected = stage.copy()
        fallback_triggered = True
        counts["fallback_reason"] = "因子匹配后样本为空，已退回同日期范围/同日类型/同小时样本"
        if primary == "bidding_space" or secondary == "bidding_space":
            counts["bidding_space_filtered_samples"] = int(len(selected))
        if primary == "renewable" or secondary == "renewable":
            counts["renewable_filtered_samples"] = int(len(selected))
        counts["ens_weather_filtered_samples"] = int(len(selected))
    counts["fallback_triggered"] = fallback_triggered
    if fallback_triggered and not counts.get("fallback_reason"):
        counts["fallback_reason"] = "样本不足，已放宽因子匹配区间"
    return selected.sort_values(["date", "hour"]), counts


def _dropped_most_step(counts: dict[str, Any]) -> str:
    sequence = [
        ("初始样本", counts.get("initial_samples", 0)),
        ("日期范围筛选", counts.get("date_range_filtered_samples", 0)),
        ("节假日筛选", counts.get("holiday_filtered_samples", 0)),
        ("同小时筛选", counts.get("same_hour_samples", 0)),
        ("竞价空间筛选", counts.get("bidding_space_filtered_samples", 0)),
        ("新能源筛选", counts.get("renewable_filtered_samples", 0)),
        ("ENS气象筛选", counts.get("ens_weather_filtered_samples", counts.get("renewable_filtered_samples", 0))),
    ]
    drops = []
    for (prev_name, prev_count), (name, count) in zip(sequence, sequence[1:]):
        drops.append((prev_count - count, name))
    return max(drops, default=(0, ""))[1]


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(number):
        return None
    return round(number, 2)


def _build_spread_distribution(delta: pd.Series, max_bins: int = 22) -> dict[str, Any]:
    values = pd.to_numeric(delta, errors="coerce").dropna().astype(float).to_numpy()
    values = values[np.isfinite(values)]
    if values.size == 0:
        return {
            "sample_count": 0,
            "bin_count": 0,
            "bins": [],
            "zero": 0.0,
            "left_var_95": None,
            "left_cvar_95": None,
            "right_var_95": None,
            "right_cvar_95": None,
            "min_spread": None,
            "max_spread": None,
        }

    bin_count = int(min(max_bins, max(8, round(np.sqrt(values.size)))))
    counts, edges = np.histogram(values, bins=bin_count)
    bins = []
    for idx, frequency in enumerate(counts):
        start = float(edges[idx])
        end = float(edges[idx + 1])
        bins.append(
            {
                "bin_start": round(start, 2),
                "bin_end": round(end, 2),
                "bin_mid": round((start + end) / 2, 2),
                "frequency": int(frequency),
            }
        )

    left_var = float(np.quantile(values, 0.05))
    right_var = float(np.quantile(values, 0.95))
    left_tail = values[values <= left_var]
    right_tail = values[values >= right_var]

    return {
        "sample_count": int(values.size),
        "bin_count": len(bins),
        "bins": bins,
        "zero": 0.0,
        "left_var_95": _safe_float(left_var),
        "left_cvar_95": _safe_float(left_tail.mean() if left_tail.size else left_var),
        "right_var_95": _safe_float(right_var),
        "right_cvar_95": _safe_float(right_tail.mean() if right_tail.size else right_var),
        "min_spread": _safe_float(values.min()),
        "max_spread": _safe_float(values.max()),
    }


def _build_raw_item(
    *,
    province: str,
    target_date: str,
    target_row: pd.Series,
    selected: pd.DataFrame,
    counts: dict[str, Any],
    rule: dict[str, Any],
    meta: dict[str, Any],
) -> dict[str, Any]:
    delta = pd.to_numeric(selected.get("delta_p", pd.Series(dtype=float)), errors="coerce").dropna()
    spread_distribution = _build_spread_distribution(delta)
    positive_count = int((delta > 0).sum())
    negative_count = int((delta < 0).sum())
    neutral_count = int((delta == 0).sum())
    valid_count = positive_count + negative_count
    sample_count = valid_count
    diagnostics = {
        "initial_samples": int(counts.get("initial_samples", 0)),
        "same_hour_samples": int(counts.get("same_hour_samples", 0)),
        "date_range_filtered_samples": int(counts.get("date_range_filtered_samples", 0)),
        "holiday_filtered_samples": int(counts.get("holiday_filtered_samples", 0)),
        "bidding_space_filtered_samples": int(counts.get("bidding_space_filtered_samples", len(selected))),
        "renewable_filtered_samples": int(counts.get("renewable_filtered_samples", len(selected))),
        "ens_weather_filtered_samples": int(counts.get("ens_weather_filtered_samples", len(selected))),
        "ens_weather_filter_applied": rule.get("primary_factor") == "ens_weather" or rule.get("secondary_factor") == "ens_weather",
        "ens_weather_available": bool(meta.get("ens_weather_available")),
        "ens_weather_source_table": meta.get("ens_weather_source_table") or "",
        "ens_weather_last_error": meta.get("ens_weather_last_error") or "",
        "ens_weather_similarity_note": counts.get("ens_weather_similarity_note", ""),
        "ens_weather_filter_threshold": counts.get("ens_weather_filter_threshold"),
        "final_samples": sample_count,
        "positive_count": positive_count,
        "negative_count": negative_count,
        "neutral_count": neutral_count,
        "valid_count": valid_count,
        "before_filter_count": int(counts.get("initial_samples", 0)),
        "base_sample_count": int(counts.get("ens_weather_filtered_samples" if rule.get("primary_factor") == "ens_weather" else "bidding_space_filtered_samples", len(selected))),
        "renewable_filter_applied": rule.get("primary_factor") == "renewable" or rule.get("secondary_factor") == "renewable",
        "after_renewable_sample_count": int(counts.get("renewable_filtered_samples", len(selected))),
        "dropped_most_step": _dropped_most_step(counts),
        "fallback_triggered": bool(counts.get("fallback_triggered", False)),
        "fallback_reason": counts.get("fallback_reason", ""),
        "sample_window_mode": "online",
        "allowed_sample_months": sorted(pd.to_datetime(selected["date"]).dt.strftime("%Y-%m").unique().tolist()) if not selected.empty else [],
        "actual_history_days_loaded": meta.get("actual_history_days_loaded"),
        "actual_sample_count_before_filter": meta.get("actual_sample_count_before_filter"),
        "used_full_history": False,
    }
    return {
        "province": province,
        "target_date": target_date,
        "timepoint": display_timepoint(int(target_row["hour"])),
        "positive_count": positive_count,
        "negative_count": negative_count,
        "neutral_count": neutral_count,
        "valid_count": valid_count,
        "sample_count": sample_count,
        "spread_distribution": spread_distribution,
        "rule_version": rule["rule_name"],
        "fallback_triggered": diagnostics["fallback_triggered"],
        "diagnostics": diagnostics,
        "initial_samples": diagnostics["initial_samples"],
        "same_hour_samples": diagnostics["same_hour_samples"],
        "date_range_filtered_samples": diagnostics["date_range_filtered_samples"],
        "holiday_filtered_samples": diagnostics["holiday_filtered_samples"],
        "bidding_space_filtered_samples": diagnostics["bidding_space_filtered_samples"],
        "renewable_filtered_samples": diagnostics["renewable_filtered_samples"],
        "ens_weather_filtered_samples": diagnostics["ens_weather_filtered_samples"],
        "actual_history_days_loaded": meta.get("actual_history_days_loaded"),
        "actual_sample_count_before_filter": meta.get("actual_sample_count_before_filter"),
    }


def query_risk(params: dict[str, Any]) -> dict[str, Any]:
    _reset_logs()
    started = time.perf_counter()
    province = params.get("province") or "宁夏"
    target_date = normalize_date(params.get("target_date") or datetime.now().strftime("%Y-%m-%d"))
    requested_hour = normalize_hour(params.get("timepoint") or "all")
    rule = _resolve_rule(params.get("rule_version"))
    _log("Risk Skill", f"query_risk started province={province}, target_date={target_date}, timepoint={params.get('timepoint')}, rule={rule['rule_id']}")

    if province != "宁夏":
        raise RiskSkillError("真实 Risk Skill MVP 当前仅接入宁夏数据库")

    needs_ens_weather = rule.get("primary_factor") == "ens_weather" or rule.get("secondary_factor") == "ens_weather"
    hist, target, meta = _load_dataset(
        target_date,
        lookback_days=int(params.get("lookback_days") or 365),
        load_ens_weather=needs_ens_weather,
        ens_lookback_days=int(params.get("ens_lookback_days") or 100),
    )
    if hist.empty:
        raise RealEmptyError("真实 Risk Skill 已执行，但历史样本为空")

    hours = [requested_hour] if requested_hour is not None else all_day_hours()
    raw_items: list[dict[str, Any]] = []
    for hour in hours:
        row_df = target.loc[target["hour"] == int(hour)].copy()
        if row_df.empty:
            row_df = pd.DataFrame([{"date": pd.Timestamp(target_date).date(), "hour": hour, "month": pd.Timestamp(target_date).month, "quarter": _quarter(pd.Timestamp(target_date).month), "day_type": _classify_day_type(pd.Timestamp(target_date).date())}])
        target_row = row_df.iloc[0]
        selected, counts = _filter_by_rule(hist, target_row, rule)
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
        "effective_sample_window": {"mode": "online", "lookback_days": 365, "rule": rule},
        "actual_history_days_loaded": meta.get("actual_history_days_loaded"),
        "actual_sample_count_before_filter": meta.get("actual_sample_count_before_filter"),
        "used_full_history": False,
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
        raise RealEmptyError("缺少真实日前/实时价格，无法计算实际方向")
    return result


def actual_directions_for_date(target_date: str) -> dict[str, dict[str, Any]]:
    target_date = normalize_date(target_date)
    engine = get_engine()
    with engine.connect() as conn:
        sql = text(
            f"""
            SELECT
              {_time_to_hour_expr('time_period')} AS hour,
              AVG(CASE WHEN spot_type = 1 THEN spot_price END) AS dayahead_price,
              AVG(CASE WHEN spot_type = 2 THEN spot_price END) AS realtime_price
            FROM t_pub_spot_price
            WHERE info_date = :target_date
            GROUP BY hour
            """
        )
        rows = conn.execute(sql, {"target_date": target_date}).mappings().all()
    results: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row["dayahead_price"] is None or row["realtime_price"] is None:
            continue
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
